FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DEBIAN_FRONTEND=noninteractive \
    VERTO_DEPLOY=1 \
    VERTO_HOST=0.0.0.0 \
    PORT=7860 \
    VERTO_DATA_DIR=/app/data \
    VERTO_CPU_THREADS=1 \
    VERTO_WHISPER_MODEL=base \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MALLOC_ARENA_MAX=2

# ffmpeg/ffprobe + libraries needed by ctranslate2 and OpenCV
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg ca-certificates curl unzip libgomp1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Deno is the JS runtime yt-dlp uses for YouTube downloads
RUN curl -fsSL https://deno.land/install.sh | DENO_INSTALL=/usr/local sh \
    && /usr/local/bin/deno --version

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY tools ./tools

RUN mkdir -p /app/data/storage/work /app/data/storage/library /app/data/storage/models \
    && useradd --create-home --uid 1000 user \
    && chown -R user:user /app
USER user
ENV HOME=/home/user

EXPOSE 7860
CMD ["python", "-m", "app"]
