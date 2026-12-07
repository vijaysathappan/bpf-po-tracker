# ==================== Stage 1: Build React SPA ====================
FROM node:22-alpine AS builder
WORKDIR /app

COPY package.json ./
COPY package-lock.json* ./
RUN npm install --no-audit --no-fund

COPY . ./
RUN npm run build


# ==================== Stage 2: Non-Root Nginx SPA + API Reverse Proxy ====================
FROM nginxinc/nginx-unprivileged:1.27-alpine

ENV FRONTEND_PORT=3000 \
    API_UPSTREAM_HOST=backend \
    API_UPSTREAM_PORT=4000

COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template

EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD wget -qO- http://127.0.0.1:${FRONTEND_PORT:-3000}/healthz >/dev/null 2>&1 || exit 1
