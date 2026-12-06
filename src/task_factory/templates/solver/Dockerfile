# Solver-run image (the factory's own Opus spec-only solve; never shipped). The task environment
# plus Claude Code pre-installed, so Harbor's claude-code agent skips its ~160 s per-trial install.
ARG BASE_IMAGE
FROM ${BASE_IMAGE}
ARG CC_VERSION=2.1.329
RUN apt-get update && apt-get install -y --no-install-recommends curl procps \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fsSL https://downloads.claude.ai/claude-code-releases/bootstrap.sh | bash -s -- ${CC_VERSION} \
    && echo 'export PATH="$HOME/.local/bin:$PATH"' >> /root/.bashrc \
    && ln -sf /root/.local/bin/claude /usr/local/bin/claude \
    && claude --version
