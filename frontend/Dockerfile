FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG VITE_USE_MOCKS=false
ARG VITE_MAX_QUERY_LENGTH=4000
ARG VITE_MAX_UPLOAD_BYTES=209715200
ENV VITE_USE_MOCKS=$VITE_USE_MOCKS VITE_MAX_QUERY_LENGTH=$VITE_MAX_QUERY_LENGTH VITE_MAX_UPLOAD_BYTES=$VITE_MAX_UPLOAD_BYTES
RUN npm run build

FROM nginx:1.28-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY nginx-frontend.inc /etc/nginx/snippets/ivi-frontend.conf
COPY nginx-tls.conf.template /etc/nginx/ivi-tls/https.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
