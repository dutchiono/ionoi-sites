# Miono.live deployment

Source: `dutchiono/ionoi-sites`, default branch `main`. Publish only `site/` to the independent Miono static web root. Use a versioned release and a `current` symlink, keeping the previous release available for rollback. Do not serve .git or project docs.

Hostnames: `miono.live` and `www.miono.live`; HTTP redirects to HTTPS after the certificate is issued. `www` redirects to the apex. Reuse the server's ACME webroot and Certbot renewal timer, but use a separate certificate for these two names. Do not change DNS or the virtual hosts for the other apps.

Run `nginx -t` before reload. Verify HTTPS on both hosts, the exact bytes for `/`, `/projects/`, and `/jobs-done/`, plus unaffected HTTPS on delocotraining.miono.live and honeydrop.app. Roll back by restoring the previous symlink/config and running a tested reload.
