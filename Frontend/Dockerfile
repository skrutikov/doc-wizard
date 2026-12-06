FROM node:22-alpine AS build
WORKDIR /web
COPY Frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY Frontend/tsconfig.json Frontend/vite.config.js ./
COPY Frontend/src ./src
RUN npm run build
FROM nginx:stable-alpine
COPY Frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 80
