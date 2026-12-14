FROM node:22-bookworm-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070 AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS python-base

FROM python-base AS python-build
WORKDIR /build
COPY pyproject.toml constraints.txt README.md LICENSE ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m venv /opt/venv \
    && /opt/venv/bin/python -m pip install -c constraints.txt . \
    && /opt/venv/bin/python -m pip check

FROM python-base AS runtime
WORKDIR /app
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin app \
    && install -d -m 0700 -o app -g app /app/data
COPY --from=python-build /opt/venv /opt/venv
COPY --from=web /src/web/dist ./web/dist
COPY configs/default.yaml ./configs/default.yaml
ENV PATH="/opt/venv/bin:${PATH}" \
    HOST=0.0.0.0 \
    PORT=7865 \
    FEEDBACK_AGENT_CONTAINER=1 \
    SQLITE_PATH=/app/data/feedback.db \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
USER app
EXPOSE 7865
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ['PORT'] + '/api/ready', timeout=3).close()"]
CMD ["python", "-m", "feedback_agent"]
