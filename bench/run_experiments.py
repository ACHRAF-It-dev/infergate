import argparse
import csv
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BENCH_DIR / "results"


def run_cmd(cmd: list[str], env_extra: dict[str, str] | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=REPO_ROOT, env=env, check=check)


def http_json(url: str, method: str = "GET", payload: dict | None = None, token: str | None = None, timeout: float = 10.0) -> tuple[int, dict | list | None]:
    headers = {}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="ignore")
        return exc.code, (json.loads(raw) if raw.startswith("{") else None)
    except urllib.error.URLError:
        return 0, None


def get_warmup_token(base_url: str) -> str:
    code, body = http_json(
        f"{base_url}/api/auth/register",
        method="POST",
        payload={"username": "bench_warmup", "password": "benchpass123"},
    )
    if code == 201 and isinstance(body, dict):
        return str(body["token"])
    code, body = http_json(
        f"{base_url}/api/auth/login",
        method="POST",
        payload={"username": "bench_warmup", "password": "benchpass123"},
    )
    if code == 200 and isinstance(body, dict):
        return str(body["token"])
    raise RuntimeError(f"Unable to authenticate warmup user (status={code})")


def wait_ready(base_url: str, required_models: list[str], timeout_s: int = 180) -> str:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        code, _ = http_json(f"{base_url}/api/health", timeout=3.0)
        if code == 200:
            break
        time.sleep(2)
    else:
        raise TimeoutError("Gateway /api/health did not become ready in time")

    token = get_warmup_token(base_url)
    while time.monotonic() < deadline:
        code, models = http_json(f"{base_url}/api/models", token=token, timeout=5.0)
        if code == 200 and isinstance(models, list):
            statuses = {m["key"]: m["status"] for m in models}
            if all(statuses.get(k) == "ok" for k in required_models):
                return token
        time.sleep(2)
    raise TimeoutError(f"Models {required_models} did not reach ok status in time")


def send_warmup(base_url: str, token: str, model_key: str, count: int) -> None:
    code, session = http_json(
        f"{base_url}/api/sessions",
        method="POST",
        token=token,
        payload={"model_key": model_key, "title": "warmup"},
    )
    if code != 201 or not isinstance(session, dict):
        raise RuntimeError(f"Warmup session failed ({code})")
    sid = session["id"]
    for _ in range(count):
        http_json(
            f"{base_url}/api/sessions/{sid}/messages",
            method="POST",
            token=token,
            payload={"content": "Reply with OK.", "max_tokens": 16, "temperature": 0.0, "seed": 42},
            timeout=120.0,
        )


def run_scenario(
    *,
    base_url: str,
    tag: str,
    model: str,
    replicas: int,
    concurrency: int,
    requests: int,
    limits: str,
    noisy: str,
) -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stop_file = RESULTS_DIR / f".stop_{tag}"
    if stop_file.exists():
        stop_file.unlink()

    stats_out = RESULTS_DIR / f"stats_{tag}.csv"
    req_out = RESULTS_DIR / f"{tag}.csv"
    summary_out = RESULTS_DIR / "summary.csv"

    logger_proc = subprocess.Popen(
        [
            sys.executable,
            str(BENCH_DIR / "stats_logger.py"),
            "--tag",
            tag,
            "--out",
            str(stats_out),
            "--interval",
            "1.0",
            "--stop-file",
            str(stop_file),
        ],
        cwd=REPO_ROOT,
    )
    try:
        run_cmd(
            [
                sys.executable,
                str(BENCH_DIR / "loadtest.py"),
                "--base-url",
                base_url,
                "--model",
                model,
                "--concurrency",
                str(concurrency),
                "--requests",
                str(requests),
                "--max-tokens",
                "128",
                "--out",
                str(req_out),
                "--tag",
                tag,
                "--replicas",
                str(replicas),
                "--limits",
                limits,
                "--noisy",
                noisy,
                "--summary",
                str(summary_out),
            ]
        )
    finally:
        stop_file.write_text("stop", encoding="utf-8")
        try:
            logger_proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            logger_proc.terminate()
            logger_proc.wait(timeout=5)
        if stop_file.exists():
            stop_file.unlink()


def set_stack(*, replicas: int, unconstrained: bool = False, with_noisy: bool = False) -> None:
    if not with_noisy:
        run_cmd(["docker", "compose", "--profile", "noisy", "stop", "noisy"], check=False)
        run_cmd(["docker", "compose", "--profile", "noisy", "rm", "-f", "noisy"], check=False)

    cmd = ["docker", "compose", "-f", "docker-compose.yml"]
    if unconstrained:
        cmd.extend(["-f", "docker-compose.unconstrained.yml"])
    if with_noisy:
        cmd.extend(["--profile", "noisy"])
    cmd.extend(["up", "-d", "--scale", f"worker-smol135={replicas}"])
    run_cmd(cmd, env_extra={"SMOL135_REPLICAS": str(replicas)})
    run_cmd(["docker", "compose", "restart", "model-lb"])


def run_exp_a(base_url: str, quick: bool) -> None:
    print("\n=== Experiment A: Horizontal Scaling (smol135, 1 vs 2 replicas) ===")
    concurrencies = [1, 2] if quick else [1, 2, 4, 8]
    warmups = 1 if quick else 3

    for replicas in (1, 2):
        set_stack(replicas=replicas, unconstrained=False, with_noisy=False)
        token = wait_ready(base_url, ["smol135"])
        send_warmup(base_url, token, "smol135", warmups)
        for c in concurrencies:
            n_req = 6 if quick else max(16, 4 * c)
            run_scenario(
                base_url=base_url,
                tag=f"A_r{replicas}_c{c}",
                model="smol135",
                replicas=replicas,
                concurrency=c,
                requests=n_req,
                limits="on",
                noisy="off",
            )


def run_exp_b(base_url: str, quick: bool) -> None:
    print("\n=== Experiment B: Noisy Neighbor Isolation (cgroups ON vs OFF) ===")
    c = 2 if quick else 4
    n_req = 6 if quick else 40
    warmups = 1 if quick else 3

    scenarios = [
        ("B0_baseline", False, False, "on", "off"),
        ("B1_noisy_limits_on", False, True, "on", "on"),
        ("B2_noisy_limits_off", True, True, "off", "on"),
    ]
    for tag, unconstrained, with_noisy, limits_lbl, noisy_lbl in scenarios:
        set_stack(replicas=1, unconstrained=unconstrained, with_noisy=with_noisy)
        token = wait_ready(base_url, ["smol135"])
        send_warmup(base_url, token, "smol135", warmups)
        run_scenario(
            base_url=base_url,
            tag=tag,
            model="smol135",
            replicas=1,
            concurrency=c,
            requests=n_req,
            limits=limits_lbl,
            noisy=noisy_lbl,
        )


def run_exp_c(base_url: str, quick: bool) -> None:
    print("\n=== Experiment C: Model Comparison (smol135 vs smol360 vs qwen05) ===")
    n_req = 4 if quick else 10
    warmups = 1 if quick else 3
    models = ["smol135", "smol360", "qwen05"]

    set_stack(replicas=2, unconstrained=False, with_noisy=False)
    token = wait_ready(base_url, models)
    for model_key in models:
        send_warmup(base_url, token, model_key, warmups)
        run_scenario(
            base_url=base_url,
            tag=f"C_{model_key}",
            model=model_key,
            replicas=2 if model_key == "smol135" else 1,
            concurrency=1,
            requests=n_req,
            limits="on",
            noisy="off",
        )


def print_summary() -> None:
    summary_path = RESULTS_DIR / "summary.csv"
    if not summary_path.exists():
        return
    print("\n=== Summary (bench/results/summary.csv) ===")
    with summary_path.open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            print(
                f"{row['tag']:20s} model={row['model']:7s} rep={row['replicas']} "
                f"c={row['concurrency']} lim={row['limits']:3s} noisy={row['noisy']:3s} "
                f"err={row['errors']}/{row['n']} rps={row['throughput_rps']} "
                f"p50={row['p50_ms']}ms p95={row['p95_ms']}ms tok/s={row['avg_tok_s']}"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run TBL345 virtualization benchmark matrix")
    parser.add_argument("--quick", action="store_true", help="Short smoke-test matrix")
    parser.add_argument("--only", choices=["A", "B", "C", "all"], default="all")
    parser.add_argument("--base-url", default="http://localhost")
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    try:
        if args.only in ("A", "all"):
            run_exp_a(base_url, args.quick)
        if args.only in ("B", "all"):
            run_exp_b(base_url, args.quick)
        if args.only in ("C", "all"):
            run_exp_c(base_url, args.quick)
    finally:
        print("\n=== Restoring default constrained stack ===")
        set_stack(replicas=2, unconstrained=False, with_noisy=False)

    print_summary()
    print("\nGenerate report charts with: python bench/plot.py")


if __name__ == "__main__":
    main()
