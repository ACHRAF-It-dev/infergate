FROM debian:bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends stress-ng \
    && rm -rf /var/lib/apt/lists/*

ENTRYPOINT ["stress-ng"]
CMD ["--cpu", "4", "--vm", "1", "--vm-bytes", "384M", "--timeout", "0"]
