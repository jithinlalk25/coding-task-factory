# Harbor environment: pallets/click at 8.5.1 (cf19179e8e2fd54c601378cec9e0d21bb12b6fb1). Identical for every task, so Docker reuses the layers.
# The source is fetched at the pinned commit and re-committed as a fresh one-commit git tree, so
# solve.sh and the grader can `git apply` and no later upstream history is visible in /app.
# Repeatable build: base image pinned by digest (multi-arch index), Python tools pinned + hash-checked
# (requirements.lock), click built without fetching anything unpinned, and every network step retried
# (a PyPI blip once failed 3 parallel builds). apt packages stay unpinned: Debian drops superseded
# versions from its mirrors, so exact apt pins would break the build over time.
FROM python:3.12-slim-bookworm@sha256:82836454a795d9d75549a9e157fd08dbac6c383292cf89e99f4248a97ce6b2ff
ENV PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 DEBIAN_FRONTEND=noninteractive
# `less` is needed by click's own pager tests: without it 24 cases of the base suite fail in the image.
RUN retry() { for i in 1 2 3 4 5; do "$@" && return 0; echo "retry $i/5: $*" >&2; sleep $((i * 5)); done; return 1; } \
    && retry apt-get -o Acquire::Retries=3 update \
    && retry apt-get -o Acquire::Retries=3 install -y --no-install-recommends git ca-certificates bash less \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN retry() { for i in 1 2 3 4 5; do "$@" && return 0; echo "retry $i/5: $*" >&2; sleep $((i * 5)); done; return 1; } \
    && git init -q /app \
    && git -C /app remote add origin https://github.com/pallets/click.git \
    && retry git -C /app fetch -q --depth 1 origin cf19179e8e2fd54c601378cec9e0d21bb12b6fb1 \
    && git -C /app checkout -q FETCH_HEAD \
    && rm -rf /app/.git \
    && git init -q /app \
    && git -C /app config user.email bench@local && git -C /app config user.name bench \
    && git -C /app config core.autocrlf false \
    && git -C /app add -A && git -C /app commit -q -m "base state" \
    && git config --global --add safe.directory /app
COPY requirements.lock /tmp/requirements.lock
RUN retry() { for i in 1 2 3 4 5; do "$@" && return 0; echo "retry $i/5: $*" >&2; sleep $((i * 5)); done; return 1; } \
    && python -m venv /opt/venv \
    && retry /opt/venv/bin/pip install --retries 10 --timeout 60 --require-hashes --only-binary :all: -r /tmp/requirements.lock \
    && /opt/venv/bin/pip install --no-build-isolation --no-deps --no-index -e /app \
    && /opt/venv/bin/pip check \
    && /opt/venv/bin/python -c "import click, sys; print('click', click.__file__); sys.exit(0 if click.__file__.startswith('/app/') else 1)"
ENV PATH="/opt/venv/bin:$PATH" VIRTUAL_ENV=/opt/venv
# Login shells (terminus-2's tmux session) re-read /etc/profile, which resets PATH and hides
# /opt/venv: agents then saw "No module named pytest" and pip-installed it from PyPI.
# profile.d runs after that reset, so a login shell gets the venv back. Checked at build time.
RUN printf 'export VIRTUAL_ENV=/opt/venv\nexport PATH="/opt/venv/bin:$PATH"\n' > /etc/profile.d/00-venv.sh \
    && env -i HOME=/root bash -lc 'command -v python | grep -qx /opt/venv/bin/python && python -c "import click, pytest; assert click.__file__.startswith(\"/app/\")" && echo "login shell OK: venv python, click + pytest"'
CMD ["/bin/bash"]
