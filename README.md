# infergate

**TR:** Konteyner Sanallaştırma ve Yük Dengeleme Tabanlı Çok Modelli Yapay Zekâ Çıkarım Platformu

A containerized multi-model CPU AI inference gateway designed for **TBL345 (Bulut Bilişimde Sanallaştırma Teknolojilerine Giriş)**. It demonstrates containerization, isolated network micro-segmentation, persistent/read-only storage virtualization, Nginx `least_conn` load balancing, and Linux `cgroups` resource governance against a noisy neighbor workload.

## Virtualization Pillars

- **Container / Application Virtualization:** `edge` (Nginx), `gateway` (FastAPI), `model-lb` (internal Nginx), `worker-smol135` (2 replicas), `worker-smol360`, `worker-qwen05` (official `ghcr.io/ggml-org/llama.cpp:server` with `--parallel 2` KV-cache slots), `postgres:16-alpine`, one-shot `model-init`, and optional `noisy` (`stress-ng`).
- **Network Virtualization & Micro-Segmentation:**
  - `frontend_net`: connects `edge` and `gateway`.
  - `backend_net` (`internal: true`): connects `gateway`, `model-lb`, model workers, `postgres`, and `noisy` with no external routing.
  - `egress_net`: isolated outbound network used solely by `model-init` to fetch verified GGUF models.
- **Storage Virtualization:** `pg_data` persists tenant-isolated users, chat sessions, messages, and telemetry; `models_data` stores GGUF weights once and mounts read-only (`:ro`) into all workers.
- **Resource Governance (`cgroups`):** Explicit CPU/RAM ceilings in `docker-compose.yml`, paired with `docker-compose.unconstrained.yml` (`!reset {}`) to compare `cgroups` ON vs. OFF during noisy-neighbor stress tests.

## Quick Start (Local Windows Docker Desktop or GCP Ubuntu VM)

Prerequisites: Docker Engine + Docker Compose (`>= 2.24`) and Python 3.10+ (for benchmarks).

```bash
cp .env.example .env
# On GCP, replace POSTGRES_PASSWORD and DATABASE_URL password with a strong secret.
docker compose up -d --build
```

The first boot automatically runs `model-init` to download ~870 MB of quantized GGUF models (`SmolLM2-135M`, `SmolLM2-360M`, `Qwen2.5-0.5B`) into `models_data`.

Check health:

```bash
docker compose ps
curl http://localhost/api/health
```

Open `http://localhost` (or your GCP VM's external IP) in a browser, register an account, and start chatting across all 3 models.

## Verification Checks

1. **Tenant isolation:** Register a second user and request the first user's `/api/sessions/{id}` — returns `404`.
2. **Load balancing:** Send multiple `smol135` requests and inspect `/api/telemetry/summary` or the Telemetry panel; `worker_addr` distributes across two replica IPs.
3. **Network isolation:**
   ```bash
   docker compose exec edge wget -qO- -T 3 http://postgres:5432 || echo "Blocked as expected"
   docker network inspect infergate_backend_net
   ```
4. **Resource limits (`cgroups`):**
   ```bash
   docker stats --no-stream
   ```
5. **Persistence:** `docker compose down && docker compose up -d` preserves all sessions and chat history in `pg_data`.

## Reproducing Section 5 Benchmarks (Run on GCP VM)

```bash
pip install -r bench/requirements.txt

# Quick smoke test locally:
python3 bench/run_experiments.py --quick

# Full Section 5 matrix (Experiments A, B, C) on GCP VM:
python3 bench/run_experiments.py
python3 bench/plot.py
```

Generated CSV logs and PNG charts are saved in `bench/results/`.

> Remember to stop the GCP VM from Google Cloud Console when not actively running tests to preserve Free Trial credits.
