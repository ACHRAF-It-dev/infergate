#!/bin/sh
set -eu

download_if_missing() {
  filename="$1"
  url="$2"
  target="/models/${filename}"

  if [ -f "$target" ]; then
    size=$(wc -c < "$target")
    if [ "$size" -gt 1048576 ]; then
      echo "[model-init] Skipping ${filename} (already exists, ${size} bytes)"
      return 0
    fi
    echo "[model-init] Re-downloading ${filename} (incomplete: ${size} bytes)"
  fi

  echo "[model-init] Downloading ${filename}..."
  attempt=1
  while [ "$attempt" -le 20 ]; do
    rc=0
    curl -fL --http1.1 -C - \
      --retry 3 --retry-all-errors --retry-delay 2 \
      --connect-timeout 30 --speed-time 15 --speed-limit 100000 \
      -o "${target}.part" "$url" || rc=$?
    if [ "$rc" -eq 0 ]; then
      mv "${target}.part" "$target"
      echo "[model-init] Downloaded ${filename}"
      return 0
    fi
    echo "[model-init] Attempt ${attempt}/20 failed (curl exit ${rc}) for ${filename}"
    if [ "$rc" -eq 33 ] || [ "$rc" -eq 22 ]; then
      rm -f "${target}.part"
    fi
    attempt=$((attempt + 1))
    sleep 2
  done

  echo "[model-init] Failed to download ${filename} after 20 attempts"
  return 1
}

mkdir -p /models

download_if_missing \
  "SmolLM2-135M-Instruct-Q4_K_M.gguf" \
  "https://huggingface.co/bartowski/SmolLM2-135M-Instruct-GGUF/resolve/main/SmolLM2-135M-Instruct-Q4_K_M.gguf"

download_if_missing \
  "SmolLM2-360M-Instruct-Q4_K_M.gguf" \
  "https://huggingface.co/bartowski/SmolLM2-360M-Instruct-GGUF/resolve/main/SmolLM2-360M-Instruct-Q4_K_M.gguf"

download_if_missing \
  "qwen2.5-0.5b-instruct-q4_k_m.gguf" \
  "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf"

echo "[model-init] Models ready:"
ls -lh /models
exit 0
