FROM python:3.13-slim

WORKDIR /app

# ffmpeg: sound and video, ping/ssh: your PCs, plocate: file search, tesseract: text in scans
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg curl iputils-ping openssh-client plocate tesseract-ocr ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY server/ server/

EXPOSE 5006 5446
HEALTHCHECK --interval=60s --timeout=5s --start-period=60s CMD curl -fsS "http://127.0.0.1:${JARVIS_HTTP_PORT:-5006}/health" || exit 1
CMD ["python", "-u", "server/jarvis_server.py"]
