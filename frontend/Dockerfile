FROM node:22-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM caddy:2.10-alpine
COPY --from=build /src/dist /srv
COPY caddy/entrypoint.sh /usr/local/bin/switchyard-web
EXPOSE 80 443
ENTRYPOINT ["/usr/local/bin/switchyard-web"]
