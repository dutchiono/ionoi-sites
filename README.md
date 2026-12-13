# Miono.live

Dutch Iono's personal website and the public home of **Jobs Done**, Dutch's consulting and app-building business. TrainerJon is the first Jobs Done client implementation and remains a separate app and repository. Miono is the name of Dutch's agent, not the product this site sells.

| Route | Source |
| --- | --- |
| / | `site/index.html` |
| /projects/ | `site/projects/index.html` |
| /jobs-done/ | `site/jobs-done/index.html` |

Serve **only** the `site/` folder. To preview locally, run `python3 -m http.server 8080 --directory site`. F.U. is not in the imported snapshot, so the missing link is omitted until its source is recovered. No separate Jobs Done domain is required.

[Earlier company positioning](docs/legacy-company-positioning.md) is kept as repo-only history; it does not change the live Jobs Done page.

The former small-business website builder roadmap is kept at [docs/legacy-builder-roadmap.md](docs/legacy-builder-roadmap.md); this migration does not ship that builder or change the Jobs Done template code.

Production: Miono.live has an isolated Nginx virtual host. Deploy a verified commit from this repository as a static release, and do not change the TrainerJon or Honeydrop virtual hosts. See [deploy/README.md](deploy/README.md).
