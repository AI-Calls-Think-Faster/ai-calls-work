root /usr/share/nginx/html;
set $api http://backend:8000;

location / {
    try_files $uri $uri/ /index.html;
}

location /api/ {
    proxy_read_timeout 180s;
    resolver 127.0.0.11 valid=10s ipv6=off;
    proxy_pass $api$request_uri;

    location ~ ^/api/v1/search/(audio|image|video)$ {
        # The API counts streamed bytes using MAX_UPLOAD_BYTES.
        client_max_body_size 0;
        proxy_request_buffering off;
        proxy_http_version 1.1;
        proxy_pass $api$request_uri;
    }
}
