# The website: built once, then served by Caddy, which also gets the https certificate and passes /api to the API.
#
#   Build:  docker compose -f infra/production/compose.yml build web      (context: the project folder)
FROM node:24-alpine AS build
WORKDIR /site
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend ./
ARG CONTACT_EMAIL
RUN test -n "$CONTACT_EMAIL" && VITE_CONTACT_EMAIL="$CONTACT_EMAIL" npm run build

FROM caddy:2-alpine
COPY infra/production/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /site/dist /srv
