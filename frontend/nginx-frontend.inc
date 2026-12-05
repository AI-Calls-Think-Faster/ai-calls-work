root /usr/share/nginx/html;

location / {
    try_files $uri $uri/ /index.html;
}

location /api/ {
    resolver 127.0.0.11 valid=10s ipv6=off;
    set $api http://backend:8000;
    proxy_pass $api$request_uri;
}
