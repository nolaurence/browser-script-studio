FROM node:20-slim AS web-builder

WORKDIR /web
COPY web/package.json web/package-lock.json* ./
RUN npm ci || npm install
COPY web/ ./
RUN npm run build

FROM python:3.11-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-browsers \
    ANONYMIZED_TELEMETRY=false

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    git \
    xvfb \
    x11vnc \
    tigervnc-tools \
    supervisor \
    procps \
    xauth \
    dbus \
    libatomic1 \
    fonts-liberation \
    fonts-noto-color-emoji \
    fonts-wqy-zenhei \
    && rm -rf /var/lib/apt/lists/*

# Install noVNC + websockify
RUN git clone --depth 1 https://github.com/novnc/noVNC.git /opt/novnc \
    && git clone --depth 1 https://github.com/novnc/websockify /opt/novnc/utils/websockify \
    && ln -s /opt/novnc/vnc.html /opt/novnc/index.html

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN mkdir -p "$PLAYWRIGHT_BROWSERS_PATH" \
    && apt-get update \
    && PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=0 playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

COPY app /app/app
COPY --from=web-builder /app/static /app/app/static
COPY supervisord.conf /etc/supervisor/conf.d/supervisord.conf

RUN mkdir -p /app/data /var/log/supervisor

EXPOSE 7788 6080 5901 9222

CMD ["/usr/bin/supervisord", "-c", "/etc/supervisor/conf.d/supervisord.conf"]
