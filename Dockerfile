FROM node:24-slim AS frontend
WORKDIR /app/frontend
RUN corepack enable
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
COPY modules/ /app/modules/
# The build checks the types of the frontend's tests too, and some share their cases with the server's.
COPY backend/tests/*.json /app/backend/tests/
# Module frontends find the app's packages through this link.
RUN ln -s frontend/node_modules /app/node_modules && pnpm build

FROM python:3.12-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends ocrmypdf tesseract-ocr tesseract-ocr-eng ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 recall \
    && install -d -o recall -g recall /data /home/recall/.cache /home/recall/.cache/huggingface
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/ ./
COPY modules/ /app/modules/
COPY extension/claude/ /app/extension/claude/
RUN uv sync --frozen --no-dev
COPY --from=frontend /app/frontend/dist /app/frontend/dist

ENV HARBOUR_DATA_DIR=/data PATH=/app/backend/.venv/bin:$PATH
VOLUME /data
USER recall
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"
CMD ["recall", "serve", "--host", "0.0.0.0", "--port", "8000"]
