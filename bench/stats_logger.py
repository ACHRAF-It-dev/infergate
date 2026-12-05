import argparse
import csv
import json
import re
import signal
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

_STOP_REQUESTED = False

_UNIT_TO_MIB = {
    "b": 1.0 / (1024.0 * 1024.0),
    "kib": 1.0 / 1024.0,
    "kb": 1000.0 / (1024.0 * 1024.0),
    "mib": 1.0,
    "mb": (1000.0 * 1000.0) / (1024.0 * 1024.0),
    "gib": 1024.0,
    "gb": (1000.0 * 1000.0 * 1000.0) / (1024.0 * 1024.0),
    "tib": 1024.0 * 1024.0,
    "tb": (1000.0**4) / (1024.0 * 1024.0),
}

_MEM_RE = re.compile(r"^\s*([0-9]*\.?[0-9]+)\s*([a-zA-Z]+)\s*$")


def _handle_signal(_signum: int, _frame: object) -> None:
    global _STOP_REQUESTED
    _STOP_REQUESTED = True


def parse_pct(raw: str) -> float:
    cleaned = raw.strip().rstrip("%")
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return 0.0


def parse_mem_mib(raw: str) -> float:
    match = _MEM_RE.match(raw or "")
    if not match:
        return 0.0
    value = float(match.group(1))
    unit = match.group(2).lower()
    factor = _UNIT_TO_MIB.get(unit, 1.0)
    return round(value * factor, 2)


def sample_docker_stats() -> list[dict[str, object]]:
    proc = subprocess.run(
        ["docker", "stats", "--no-stream", "--format", "{{json .}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return []

    records: list[dict[str, object]] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue

        name = item.get("Name") or item.get("Container") or ""
        if "infergate" not in name.lower():
            continue

        mem_usage = item.get("MemUsage") or "0MiB / 0MiB"
        parts = mem_usage.split("/", 1)
        used_mib = parse_mem_mib(parts[0])
        limit_mib = parse_mem_mib(parts[1]) if len(parts) > 1 else 0.0

        records.append(
            {
                "container": name,
                "cpu_pct": parse_pct(item.get("CPUPerc", "0%")),
                "mem_used_mib": used_mib,
                "mem_limit_mib": limit_mib,
                "mem_pct": parse_pct(item.get("MemPerc", "0%")),
            }
        )
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description="Log docker stats to CSV")
    parser.add_argument("--tag", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--stop-file", default="")
    args = parser.parse_args()

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    stop_path = Path(args.stop_file) if args.stop_file else None

    fieldnames = [
        "ts",
        "tag",
        "container",
        "cpu_pct",
        "mem_used_mib",
        "mem_limit_mib",
        "mem_pct",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        fh.flush()

        while not _STOP_REQUESTED:
            if stop_path is not None and stop_path.exists():
                break
            tick_start = time.monotonic()
            ts = datetime.now(timezone.utc).isoformat()
            for rec in sample_docker_stats():
                writer.writerow({"ts": ts, "tag": args.tag, **rec})
            fh.flush()

            elapsed = time.monotonic() - tick_start
            sleep_for = max(0.05, args.interval - elapsed)
            time.sleep(sleep_for)


if __name__ == "__main__":
    main()
