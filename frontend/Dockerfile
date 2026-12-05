FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG VITE_USE_MOCKS=true
ENV VITE_USE_MOCKS=$VITE_USE_MOCKS
RUN npm run build

FROM nginx:1.28-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY nginx-frontend.inc /etc/nginx/snippets/ivi-frontend.conf
COPY nginx-tls.conf.template /etc/nginx/ivi-tls/https.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
