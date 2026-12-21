# Vision Team home page: __DOMAIN__   (written by scripts/landing.sh, safe to regenerate)
<VirtualHost *:80>
    ServerName __DOMAIN__
    __ALIAS__
    DocumentRoot __DOCROOT__
    <Directory __DOCROOT__>
        Require all granted
    </Directory>
    RewriteEngine On
    RewriteCond %{REQUEST_URI} !^/\.well-known/acme-challenge/
    RewriteRule ^ https://__DOMAIN__%{REQUEST_URI} [R=301,L]
</VirtualHost>
#__HTTPS__
<VirtualHost *:443>
    ServerName __DOMAIN__
    __ALIAS__
    DocumentRoot __DOCROOT__
    <Directory __DOCROOT__>
        Options -Indexes -FollowSymLinks
        AllowOverride None
        Require all granted
    </Directory>
    RewriteEngine On
    RewriteCond %{HTTP_HOST} !^__DOMAIN_RE__$ [NC]
    RewriteRule ^ https://__DOMAIN__%{REQUEST_URI} [R=301,L]

    Header always set Strict-Transport-Security "max-age=31536000"
    Header always set X-Content-Type-Options "nosniff"
    Header always set Referrer-Policy "strict-origin-when-cross-origin"
    Header always set Content-Security-Policy "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; frame-ancestors 'none'; base-uri 'self'"
    <FilesMatch "\.(woff2|png)$">
        Header set Cache-Control "public, max-age=604800"
    </FilesMatch>

    SSLEngine on
    Include /etc/letsencrypt/options-ssl-apache.conf
    SSLCertificateFile /etc/letsencrypt/live/__DOMAIN__/fullchain.pem
    SSLCertificateKeyFile /etc/letsencrypt/live/__DOMAIN__/privkey.pem

    ErrorLog ${APACHE_LOG_DIR}/__DOMAIN___error.log
    CustomLog ${APACHE_LOG_DIR}/__DOMAIN___access.log combined
</VirtualHost>
