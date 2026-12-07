# The hosted demo (docs/DECISIONS.md > Showcase): the app in demo mode, on the demo library built beforehand
# (`uv run masterz demo build` → demo/library/, git-ignored but sent with the build). Deployed on Fly.io: fly.toml.

# 1. The app's frontend (web/dist)
FROM node:26-slim AS web
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
# The about tab reads the version (pyproject.toml) and the changelog tab CHANGELOG.md, at build time
COPY pyproject.toml CHANGELOG.md /app/
COPY web/ ./
RUN npm run build

# 2. The server: Python, ffmpeg and mp3gain (https://docs.astral.sh/uv/guides/integration/docker/)
FROM python:3.14-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg mp3gain && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src/ src/
RUN uv sync --frozen --no-dev
COPY --from=web /app/web/dist web/dist
# Sessions live next to the library (same file system): the demo tracks are hard-linked, not copied
ENV MASTERZ_DEMO=1 MASTERZ_DEMO_SESSIONS=/app/sessions PATH=/app/.venv/bin:$PATH
RUN useradd --create-home masterz && mkdir /app/sessions && chown masterz /app/sessions
# Owned by the server's user: Linux only hard-links files you own (fs.protected_hardlinks); still read-only (0444)
COPY --chown=masterz demo/library/ demo/library/
USER masterz
EXPOSE 8080
CMD ["uvicorn", "masterz.server:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--forwarded-allow-ips", "*"]
