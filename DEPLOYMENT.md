# Miono.live deployment

The canonical site is the `site/` folder in this repository. Deploy the reviewed main commit, not the Trainer repo or a different tree. The public release content belongs to the dedicated `site-miono` account; the operator manages atomic release promotion at `/var/www/miono-site/current`. Do not run builds or download release files as root. Nginx routing and certificates remain operator-controlled.

Preserve the business pages and the Other download page. For Android releases use the existing signing identity, increasing version code and a matching public release manifest and APK SHA-256. The site must never include any private account/snapshot/setup file.

Use the existing canonical vhost. Do not add a new domain, DNS record, SSH key, or sudo rule in a routine deploy. Keep credentials and data out of the public tree. On a pinned candidate, run `python3 -B scripts/verify-static-site.py /path/to/staged/site` and `python3 -B scripts/smoke-static-release.py /path/to/staged/site` before promotion. The second check serves the staged bytes on loopback: it does not publish them or replace the operator’s HTTPS and rollback checks. Retain the prior release. The operator's detailed routing and recovery note is available as `/srv/miono/DEPLOYMENT.md` on Miono.

After a separately authorized pointer switch, run `python3 -B scripts/verify-live-static-release.py --candidate /path/to/reviewed/site --origin-ip <verified-origin-IP>` against the pinned candidate tree, not a newly read `current` target. Point origin at the verified same-site address; HTTPS hostname and certificate validation remain enabled for both the public and direct origin requests. The gate compares seven known public pages/styles byte-for-byte and refuses redirects, TLS failure, or drift. It neither checks private account/download routes nor changes the host. If it fails, follow the scoped pointer rollback and verify against the retained old release. CI only runs the gate against isolated fixture origins.

The existing reviewed-main CI reports which complete content it observed at public HTTPS: `candidate` (all seven checked routes match the reviewed main tree), `previous-reviewed` (all seven match its immediately prior distinct reviewed tree; the new candidate was **not** observed), or a failing mismatch/transport result. This report classifies checked bytes only, not origin, APK, rollout provenance, or rollback. It fails rather than treating a mixture or unreviewed third tree as healthy. It does not trigger publication or poll, and PRs run fixture TLS checks only. Keep using the separate public+origin gate after any authorized switch.

## Whole-tree release receipt

Reviewed main CI now emits a deterministic manifest of **every tracked `site/` file**, including byte length and SHA-256, the exact Git commit and site tree, and the same checked route mappings. The retained CI artifact is JSON only, not a new published site package. Its SHA-256 is independently recorded in the GitHub job summary. An artifact is not authorization to deploy or evidence a deployment happened.

For a separately authorized release, obtain the receipt and independently record its manifest SHA-256 and full commit from the corresponding successful main run. From that pinned repository checkout, produce the stage with `git archive <full-reviewed-commit> site/ | tar -x -C <empty-stage-parent>`. Keep the downloaded manifest outside the public stage. Before the existing scoped switch, use:
```sh
python3 -B scripts/static-release-manifest.py verify \
  --commit <full-reviewed-commit> --stage <empty-stage-parent>/site \
  --manifest <receipt-path> --sha256 <independently-recorded-manifest-hash>
```
A matching receipt neither replaces the local policy/served-route checks nor the live public+origin smoke and rollback checks. A stage with a changed, missing, added or linked file fails closed even if those seven public route bytes happen to match.
