# Vendored fonts — IBM Plex

The `plex_ledger` CV / cover-letter template (`app/templates/{cv,letter}/plex_ledger.css`)
renders in IBM Plex Sans + IBM Plex Mono. Debian bookworm (the `python:3.12-slim`
base) has no `fonts-ibm-plex` package, so the faces are vendored here and copied
into the image by `backend/Dockerfile` (then `fc-cache`).

- **Source:** https://github.com/IBM/plex, tag `6.4.2` (via jsDelivr).
- **License:** SIL Open Font License 1.1 — see `LICENSE.txt`.
- **Weights** (only those the stylesheet uses): Sans Regular/SemiBold/Bold,
  Mono Regular/Medium.

To refresh, re-download the same five `*.ttf` from the matching tag's
`IBM-Plex-Sans/fonts/complete/ttf/` and `IBM-Plex-Mono/fonts/complete/ttf/`.
