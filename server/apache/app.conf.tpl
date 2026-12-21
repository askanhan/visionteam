# Vision Team practice: __DOMAIN__   (written by scripts/new-tenant.sh, safe to regenerate)
# Needs: a2enmod ssl headers proxy proxy_http rewrite
<VirtualHost *:80>
    ServerName __DOMAIN__
    DocumentRoot __DOCROOT__
    <Directory __DOCROOT__>
        Require all granted
    </Directory>
    RewriteEngine On
    RewriteCond %{REQUEST_URI} !^/\.well-known/acme-challenge/
    RewriteRule ^ https://%{HTTP_HOST}%{REQUEST_URI} [R=301,L]
</VirtualHost>
#__HTTPS__
<VirtualHost *:443>
    ServerName __DOMAIN__
    DocumentRoot __DOCROOT__

    <Directory __DOCROOT__>
        Options -Indexes -FollowSymLinks
        AllowOverride None
        Require all granted
        FallbackResource /index.html
    </Directory>

    Header always set Strict-Transport-Security "max-age=31536000"
    Header always set X-Content-Type-Options "nosniff"
    Header always set Referrer-Policy "same-origin"
    Header always set X-Frame-Options "DENY"
    Header always set Permissions-Policy "camera=(), microphone=(), geolocation=()"
    Header always set Content-Security-Policy "default-src 'self'; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"

    <FilesMatch "\.(css|js|woff2|png)$">
        Header set Cache-Control "public, max-age=604800"
    </FilesMatch>
    <FilesMatch "^(index\.html|sw\.js)$">
        Header set Cache-Control "no-cache"
    </FilesMatch>

    # API: one backend for all practices; it recognises the practice from the Host header
    ProxyPreserveHost On
    ProxyPass        /api/ http://127.0.0.1:8010/api/ timeout=60
    ProxyPassReverse /api/ http://127.0.0.1:8010/api/
    RequestHeader set X-Forwarded-Proto "https"
    <Location /api/>
        LimitRequestBody 12582912
    </Location>

    SSLEngine on
    Include /etc/letsencrypt/options-ssl-apache.conf
    SSLCertificateFile /etc/letsencrypt/live/__DOMAIN__/fullchain.pem
    SSLCertificateKeyFile /etc/letsencrypt/live/__DOMAIN__/privkey.pem

    ErrorLog ${APACHE_LOG_DIR}/__DOMAIN___error.log
    CustomLog ${APACHE_LOG_DIR}/__DOMAIN___access.log combined
</VirtualHost>
