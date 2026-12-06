# Factory image: the `factory` CLI with Docker, Compose, git and Harbor, for hosts without Python or uv.
# It drives the HOST's Docker through the mounted socket (task images and test containers run as
# siblings, not nested). Use scripts/factory-docker, which mounts the repo at the same absolute path:
# the daemon resolves bind-mount paths on the host, and all local state (.factory/, runs/) is in the repo.
# Every base image is pinned by digest (multi-arch index: linux/amd64 + linux/arm64); Python
# dependencies come from uv.lock.
FROM docker:29.7.2-cli@sha256:3f4743208d2338c934d7b8bcfbe1bb54c0b2355c510ad5e0f31c0c4a54bd704e AS docker-cli
FROM docker/compose-bin:v5.7.1@sha256:6a6704a7ccbc45eb4cc7e5b71dba685e9bc23705c580430f15034b2b5e46ec2b AS compose
FROM docker/buildx-bin:0.38.2@sha256:1fb51a05e9455e21396698b774446ff80d80fd53f17079d82aaee9c195f962f9 AS buildx
FROM ghcr.io/astral-sh/uv:0.12.9@sha256:8b940d3a9d65bed080436972241af2e21c84b5e8c9193f7014ed71479ee795ff AS uv

FROM python:3.12-slim-bookworm@sha256:82836454a795d9d75549a9e157fd08dbac6c383292cf89e99f4248a97ce6b2ff
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DEBIAN_FRONTEND=noninteractive \
    UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
RUN apt-get -o Acquire::Retries=3 update \
    && apt-get -o Acquire::Retries=3 install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=compose /docker-compose /usr/local/lib/docker/cli-plugins/docker-compose
# buildx: without it Compose falls back to the classic builder, which ignores the host's BuildKit
# cache and pulls every base image again (Harbor builds each task's environment through Compose).
COPY --from=buildx /buildx /usr/local/lib/docker/cli-plugins/docker-buildx
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /opt/factory
COPY pyproject.toml uv.lock LICENSE README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable \
    && rm -rf /root/.cache/uv
# Runs as the host user on Linux (scripts/factory-docker): HOME must exist for any uid, and git
# must accept a repo owned by another uid (the mounted checkout).
RUN mkdir -m 1777 /home/factory && git config --system --add safe.directory '*'
ENV PATH="/opt/factory/.venv/bin:$PATH" HOME=/home/factory
RUN factory --help >/dev/null && harbor --version && docker --version && docker compose version && docker buildx version
ENTRYPOINT ["factory"]
CMD ["--help"]
