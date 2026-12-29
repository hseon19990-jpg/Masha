FROM node:22-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip ffmpeg ca-certificates \
 && npm i -g @railway/cli \
 && pip install --no-cache-dir --break-system-packages requests "yt-dlp[default]" gallery-dl
COPY --from=denoland/deno:bin /deno /usr/local/bin/deno
WORKDIR /app
COPY *.py ./
CMD ["python3", "-u", "main.py"]
