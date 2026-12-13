# Build the studio, then run the API as a non-root user.
FROM node:22-bookworm-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
WORKDIR /app
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin app \
    && mkdir -p /app/data \
    && chown -R app:app /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY configs ./configs
RUN pip install --no-cache-dir .
COPY --from=web --chown=app:app /src/web/dist ./web/dist
USER app
ENV HOST=0.0.0.0 \
    PORT=7865 \
    SQLITE_PATH=/app/data/feedback.db \
    PYTHONUNBUFFERED=1
EXPOSE 7865
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7865/api/health')"]
CMD ["python", "-m", "feedback_agent"]
