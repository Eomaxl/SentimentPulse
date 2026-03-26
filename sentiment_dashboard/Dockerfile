# ── Stage 1: build ────────────────────────────────────────────────────────────
FROM node:20-alpine AS builder
WORKDIR /app

COPY sentiment_dashboard/package.json sentiment_dashboard/package-lock.json* ./
RUN npm ci --prefer-offline

COPY sentiment_dashboard/ .
# Point API proxy at sentiment-api container inside Docker network
ENV VITE_API_BASE=http://sentiment-api:8081
RUN npm run build

# ── Stage 2: serve with nginx ─────────────────────────────────────────────────
FROM nginx:1.27-alpine AS runtime

# Custom nginx config: proxy /v1 to sentiment-api, serve static otherwise
COPY sentiment_dashboard/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 3001
HEALTHCHECK --interval=15s --timeout=3s --retries=3 \
    CMD wget -qO- http://localhost:3001/ || exit 1
