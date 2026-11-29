# ---------- Stage 1: build the React frontend ----------
FROM node:22-slim AS frontend
WORKDIR /fe
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- Stage 2: Flask + YOLO backend that also serves the built frontend ----------
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_ENV=production \
    PORT=7860 \
    YOLO_CONFIG_DIR=/tmp/Ultralytics

RUN apt-get update \
 && apt-get install -y --no-install-recommends libglib2.0-0 libgl1 libgomp1 \
 && rm -rf /var/lib/apt/lists/*

# Hugging Face Spaces runs containers as user id 1000
RUN useradd -m -u 1000 user
WORKDIR /app

COPY backend/requirements.txt ./requirements.txt
# CPU-only PyTorch (much smaller than the default CUDA build), then the rest.
RUN pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu \
 && pip install -r requirements.txt \
 && pip uninstall -y opencv-python \
 && pip install --force-reinstall --no-deps opencv-python-headless

COPY --chown=user:user backend/ /app/backend/
COPY --from=frontend --chown=user:user /fe/dist /app/backend/static_dist
RUN chown -R user:user /app

USER user
WORKDIR /app/backend
EXPOSE 7860

# 1 worker = the YOLO model is loaded once (saves RAM); threads handle concurrent requests.
CMD ["sh", "-c", "gunicorn -w 1 --threads 4 --timeout 180 -b 0.0.0.0:${PORT} app:app"]
