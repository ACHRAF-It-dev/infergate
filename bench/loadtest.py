import argparse
import asyncio
import csv
import math
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

PROMPT = "Explain in three sentences why virtualization improves server utilization."


def percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


async def ensure_user_token(client: httpx.AsyncClient, username: str, password: str) -> str:
    reg = await client.post(
        "/api/auth/register",
        json={"username": username, "password": password},
    )
    if reg.status_code == 201:
        return reg.json()["token"]
    if reg.status_code == 409:
        login = await client.post(
            "/api/auth/login",
            json={"username": username, "password": password},
        )
        login.raise_for_status()
        return login.json()["token"]
    reg.raise_for_status()
    raise RuntimeError(f"Unexpected auth status: {reg.status_code}")


async def create_session(client: httpx.AsyncClient, token: str, model_key: str) -> str:
    resp = await client.post(
        "/api/sessions",
        headers={"Authorization": f"Bearer {token}"},
        json={"model_key": model_key, "title": "bench"},
    )
    resp.raise_for_status()
    return resp.json()["id"]


async def run_loadtest(args: argparse.Namespace) -> None:
    limits = httpx.Limits(
        max_connections=max(32, args.concurrency * 4),
        max_keepalive_connections=max(16, args.concurrency * 2),
    )
    timeout = httpx.Timeout(180.0, connect=10.0)

    async with httpx.AsyncClient(
        base_url=args.base_url.rstrip("/"),
        limits=limits,
        timeout=timeout,
    ) as client:
        # Untimed tenant & session preparation.
        users: list[tuple[str, str]] = []
        for i in range(args.concurrency):
            uname = f"bench_user_{i}"
            token = await ensure_user_token(client, uname, "benchpass123")
            users.append((uname, token))

        sessions: list[tuple[str, str, str]] = []
        for idx in range(args.requests):
            uname, token = users[idx % len(users)]
            sid = await create_session(client, token, args.model)
            sessions.append((uname, token, sid))

        sem = asyncio.Semaphore(args.concurrency)
        rows: list[dict[str, object]] = [{} for _ in range(args.requests)]

        async def worker_task(idx: int, uname: str, token: str, sid: str) -> None:
            async with sem:
                ts_start = datetime.now(timezone.utc).isoformat()
                t0 = time.perf_counter()
                status_code = 0
                ok = False
                gw_ms = ""
                inf_ms = ""
                comp_tok = ""
                tok_s = ""
                worker_addr = ""

                try:
                    resp = await client.post(
                        f"/api/sessions/{sid}/messages",
                        headers={"Authorization": f"Bearer {token}"},
                        json={
                            "content": PROMPT,
                            "max_tokens": args.max_tokens,
                            "temperature": 0.0,
                            "seed": 42,
                        },
                    )
                    status_code = resp.status_code
                    if resp.status_code == 200:
                        ok = True
                        body = resp.json()
                        tel = body.get("telemetry") or {}
                        gw_ms = tel.get("gateway_latency_ms", "")
                        inf_ms = tel.get("inference_ms", "")
                        comp_tok = tel.get("completion_tokens", "")
                        tok_s = tel.get("tokens_per_sec", "")
                        worker_addr = tel.get("worker_addr") or ""
                except httpx.HTTPError:
                    status_code = 0
                    ok = False

                client_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                rows[idx] = {
                    "tag": args.tag,
                    "ts_start": ts_start,
                    "user": uname,
                    "model": args.model,
                    "status_code": status_code,
                    "ok": ok,
                    "client_latency_ms": client_ms,
                    "gateway_latency_ms": gw_ms if gw_ms is not None else "",
                    "inference_ms": inf_ms if inf_ms is not None else "",
                    "completion_tokens": comp_tok if comp_tok is not None else "",
                    "tokens_per_sec": tok_s if tok_s is not None else "",
                    "worker_addr": worker_addr,
                }

        wall_start = time.perf_counter()
        await asyncio.gather(
            *(worker_task(i, u, tok, sid) for i, (u, tok, sid) in enumerate(sessions))
        )
        wall_s = max(0.001, time.perf_counter() - wall_start)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "tag",
        "ts_start",
        "user",
        "model",
        "status_code",
        "ok",
        "client_latency_ms",
        "gateway_latency_ms",
        "inference_ms",
        "completion_tokens",
        "tokens_per_sec",
        "worker_addr",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    ok_latencies = sorted(
        float(r["client_latency_ms"]) for r in rows if r["ok"] is True
    )
    tok_s_vals = [
        float(r["tokens_per_sec"])
        for r in rows
        if r["ok"] is True and r["tokens_per_sec"] != ""
    ]
    n_total = len(rows)
    n_ok = len(ok_latencies)
    n_errors = n_total - n_ok
    error_rate = round(n_errors / n_total, 4) if n_total else 0.0
    throughput_rps = round(n_ok / wall_s, 4)
    p50_ms = round(percentile(ok_latencies, 50), 2)
    p95_ms = round(percentile(ok_latencies, 95), 2)
    p99_ms = round(percentile(ok_latencies, 99), 2)
    avg_tok_s = round(sum(tok_s_vals) / len(tok_s_vals), 2) if tok_s_vals else 0.0

    summary_path = Path(args.summary)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_fields = [
        "tag",
        "model",
        "replicas",
        "concurrency",
        "limits",
        "noisy",
        "n",
        "errors",
        "error_rate",
        "throughput_rps",
        "p50_ms",
        "p95_ms",
        "p99_ms",
        "avg_tok_s",
        "wall_s",
    ]
    write_header = not summary_path.exists() or summary_path.stat().st_size == 0
    with summary_path.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=summary_fields)
        if write_header:
            writer.writeheader()
        writer.writerow(
            {
                "tag": args.tag,
                "model": args.model,
                "replicas": args.replicas,
                "concurrency": args.concurrency,
                "limits": args.limits,
                "noisy": args.noisy,
                "n": n_total,
                "errors": n_errors,
                "error_rate": error_rate,
                "throughput_rps": throughput_rps,
                "p50_ms": p50_ms,
                "p95_ms": p95_ms,
                "p99_ms": p99_ms,
                "avg_tok_s": avg_tok_s,
                "wall_s": round(wall_s, 3),
            }
        )

    print(
        f"[{args.tag}] n={n_total} err={n_errors} rps={throughput_rps} "
        f"p50={p50_ms}ms p95={p95_ms}ms tok/s={avg_tok_s} wall={wall_s:.2f}s"
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="infergate async load generator")
    parser.add_argument("--base-url", default="http://localhost")
    parser.add_argument("--model", default="smol135")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--requests", type=int, default=40)
    parser.add_argument("--max-tokens", type=int, default=128)
    parser.add_argument("--out", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--replicas", type=int, default=2)
    parser.add_argument("--limits", default="on")
    parser.add_argument("--noisy", default="off")
    parser.add_argument("--summary", default="bench/results/summary.csv")
    return parser.parse_args()


if __name__ == "__main__":
    asyncio.run(run_loadtest(parse_args()))
