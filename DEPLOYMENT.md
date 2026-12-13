# Miono.live deployment

The canonical site is the `site/` folder in this repository. Deploy the reviewed main commit, not the Trainer repo or a different tree. The public release content belongs to the dedicated `site-miono` account; the operator manages atomic release promotion at `/var/www/miono-site/current`. Do not run builds or download release files as root. Nginx routing and certificates remain operator-controlled.

Preserve the business pages and the Other download page. For Android releases use the existing signing identity, increasing version code and a matching public release manifest and APK SHA-256. The site must never include any private account/snapshot/setup file.

Use the existing canonical vhost. Do not add a new domain, DNS record, SSH key, or sudo rule in a routine deploy. Keep credentials and data out of the public tree. On a pinned candidate, run `python3 -B scripts/verify-static-site.py /path/to/staged/site` and `python3 -B scripts/smoke-static-release.py /path/to/staged/site` before promotion. The second check serves the staged bytes on loopback: it does not publish them or replace the operator’s HTTPS and rollback checks. Retain the prior release. The operator's detailed routing and recovery note is available as `/srv/miono/DEPLOYMENT.md` on Miono.
