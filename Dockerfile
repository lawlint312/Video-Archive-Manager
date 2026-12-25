# syntax=docker/dockerfile:1
#
# Video Archive Manager in a container — README.md, "Installing with Docker".
#
#   docker compose up -d --build                 (docker-compose.yml)
#   docker build -t vam .                        basic image, ~600 MB
#   docker build -t vam:ai --target ai .         + face recognition and person
#                                                  detection (~12 GB, NVIDIA)
#
# One process serves the API and the built frontend on port 8301, the same as
# run-server.bat. Node is only needed to build the frontend, in its own stage.

# ── frontend ────────────────────────────────────────────────────────────────
FROM node:22-slim AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ── external programs ───────────────────────────────────────────────────────
# FFmpeg: Debian's own is 7.1, and VAM uses `-drop_changed` (decode checks,
# audio repair, conversion), which needs 8. The static build from BtbN has
# NVENC/NVDEC and scale_cuda, like the Windows build from gyan.dev.
# The URL is a build argument so a release can be pinned.
FROM debian:trixie-slim AS ffmpeg
ARG FFMPEG_URL=https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-n8.1-latest-linux64-gpl-8.1.tar.xz
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl xz-utils \
 && mkdir -p /out \
 && curl -fsSL "$FFMPEG_URL" | tar -xJ -C /tmp \
 && cp /tmp/ffmpeg-*/bin/ffmpeg /tmp/ffmpeg-*/bin/ffprobe /out/ \
 && cp /tmp/ffmpeg-*/LICENSE.txt /out/FFMPEG-LICENSE.txt

# GPAC's MP4Box (frame-timing repair, core/retime.py). Debian no longer
# packages GPAC, and GPAC's own .deb is built for Ubuntu's FFmpeg 6 libraries,
# which Debian 13 does not have — so a static MP4Box is compiled from the
# release tag (the same 26.07 as on Windows). Its built-in importers cover
# what retime uses: raw H.264/HEVC with `:fps`, AAC with `:delay`.
FROM debian:trixie-slim AS gpac
ARG GPAC_TAG=v26.07.0
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates git build-essential pkg-config zlib1g-dev \
 && git clone --depth 1 --branch "$GPAC_TAG" https://github.com/gpac/gpac.git /gpac \
 && cd /gpac && ./configure --static-bin && make -j"$(nproc)" \
 && mkdir -p /out && cp bin/gcc/MP4Box /out/ && cp COPYING /out/GPAC-LICENSE.txt

# ── the server ──────────────────────────────────────────────────────────────
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VAM_HOST=0.0.0.0 \
    VAM_PORT=8301 \
    VAM_DATA_DIR=/data \
    VAM_CACHE_DIR=/cache \
    VAM_MEDIA_ROOTS= \
    VAM_IMAGE=base \
    HOME=/data/.home \
    TZ=UTC \
    PUID=1000 \
    PGID=1000 \
    UMASK=022 \
    NVIDIA_DRIVER_CAPABILITIES=compute,video,utility

# tzdata: schedules and logs use local time (TZ). The DejaVu font is the
# contact sheet's time stamp on Linux (core/contactsheet.py `_FONTS`).
RUN apt-get update \
 && apt-get install -y --no-install-recommends tzdata fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*
COPY --from=ffmpeg /out/ffmpeg /out/ffprobe /usr/local/bin/
COPY --from=ffmpeg /out/FFMPEG-LICENSE.txt /usr/share/doc/ffmpeg/LICENSE.txt
COPY --from=gpac /out/MP4Box /usr/local/bin/
COPY --from=gpac /out/GPAC-LICENSE.txt /usr/share/doc/gpac/LICENSE.txt

WORKDIR /app/backend
COPY backend/requirements.txt ./
# Pillow and numpy are the "recommended" tier on Windows (contact sheets,
# photo thumbnails, image dedup, similar-photo sorting); in the image they
# are simply included.
RUN pip install --no-cache-dir -r requirements.txt Pillow "numpy>=2.0"

COPY VERSION /app/VERSION
COPY backend/app ./app
COPY --from=frontend /src/frontend/dist /app/frontend/dist
COPY docker/entrypoint.sh /usr/local/bin/vam-entrypoint
RUN chmod 755 /usr/local/bin/vam-entrypoint \
 && mkdir -p /data /cache

VOLUME ["/data", "/cache"]
EXPOSE 8301
HEALTHCHECK --interval=60s --timeout=10s --start-period=60s \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/api/health' % os.environ.get('VAM_PORT','8301'), timeout=8)" || exit 1

ENTRYPOINT ["vam-entrypoint"]
# Same as run-server.bat. Not `exec uvicorn`: the entrypoint drops to PUID
# first, then runs this.
CMD ["sh", "-c", "exec python -m uvicorn app.main:app --host \"$VAM_HOST\" --port \"$VAM_PORT\""]

# ── with the AI features ────────────────────────────────────────────────────
# requirements-ai.txt is the CUDA 13 build of PyTorch and onnxruntime; it
# needs an NVIDIA driver 580+ on the host and the NVIDIA Container Toolkit.
# insightface has no wheel and is compiled here, so the compiler is added and
# taken away again in the same layer. libgl1/libglib2.0-0: OpenCV (pulled in
# by insightface and ultralytics) will not import without them.
FROM base AS ai
# the face / person pages tell "no AI in this image" from "a package is broken"
ENV VAM_IMAGE=ai
COPY backend/requirements-ai.txt ./
RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential libgl1 libglib2.0-0 \
 && pip install --no-cache-dir -r requirements-ai.txt \
 && apt-get purge -y build-essential && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/*

# the default target is the basic image
FROM base
