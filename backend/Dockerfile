# Kept in lockstep with .github/workflows/ci.yml's python-version and with
# pyproject's requires-python. Bumped 3.12 -> 3.13 on 2026-08-21 after CI had
# been testing 3.13 against a 3.12 production image for months; verified by
# running the full suite on a clean 3.13 venv (712 passed, native WeasyPrint /
# psycopg wheels resolve). If you change this, change ci.yml in the same commit.
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

# WeasyPrint system deps (for M4) + pandoc (markdown→DOCX via pypandoc, used
# by the cover-letter and tailored-CV download endpoints — see services/pdf.py).
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        libharfbuzz0b \
        libcairo2 \
        libgdk-pixbuf-2.0-0 \
        fonts-inter \
        fonts-dejavu \
        fonts-liberation \
        fonts-lato \
        fontconfig \
        pandoc \
        postgresql-client \
        openssl \
    && rm -rf /var/lib/apt/lists/*

# ── pg_dump must be NEWER THAN OR EQUAL TO the server ────────────────────────
# A pg_dump older than the server refuses to dump it (the reverse is fine).
# Production is Postgres 16, and Debian bookworm's default repo ships
# postgresql-client-15 — so on some base images the line above installs a client
# that CANNOT back up production.
#
# Rather than pin a PGDG repo and hope, assert it here. This fails the BUILD,
# which is loud and immediate, instead of shipping an image whose nightly backup
# dies every night in a log nobody reads. If this ever trips, add the PGDG apt
# repo and install postgresql-client-16 explicitly.
#
# `openssl` above is for the at-rest encryption of the dump. The CLI rather than
# doing it in Python specifically so the RESTORE step is a command anyone can run
# from any machine, without this repo checked out — see services/backup.py.
RUN set -eu; \
    v="$(pg_dump --version | grep -oE '[0-9]+' | head -1)"; \
    echo "pg_dump major version: $v"; \
    [ "$v" -ge 16 ] || { \
        echo "FATAL: pg_dump $v cannot dump the Postgres 16 server." >&2; \
        echo "Add the PGDG apt repo and install postgresql-client-16." >&2; \
        exit 1; \
    }

# Vendored IBM Plex faces for the plex_ledger template — Debian bookworm has
# no fonts-ibm-plex package, so the OFL TTFs live in backend/fonts/ (see its
# README) and are registered here. Kept above the app COPY so editing code
# doesn't bust this layer. Other templates use the packaged fonts above.
COPY fonts/ibm-plex/*.ttf /usr/share/fonts/truetype/ibm-plex/
RUN fc-cache -f

WORKDIR /app

# ── Dependencies: installed from uv.lock, NOT re-resolved ─────────────────────
# This used to be `pip install -e .`, which re-resolved from PyPI on EVERY image
# build against the floor-only constraints in pyproject (`anthropic>=0.40` and
# friends). uv.lock existed the whole time and the build ignored it.
#
# That took production down on 2026-08-21: a documentation-only commit triggered
# a rebuild, the rebuild pulled anthropic 0.122 -> 1.0.0 (a MAJOR bump, happily
# admitted by `>=0.40`), 1.0.0 moved its vendored httpx to `httpx2`, and every
# LLM call began failing instantly with a TypeError deep inside
# socket.create_connection. Nothing in the diff was related. The same drift also
# meant a green local test suite proved nothing about CI, which it then didn't.
#
# uv is pinned by digest-free tag deliberately matched to the local toolchain;
# bump both together. `--require-hashes` comes free with the export and gets us
# supply-chain integrity as well as reproducibility.
COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv export --frozen --no-dev --no-emit-project --format requirements-txt \
        -o /tmp/requirements.txt \
 && pip install --upgrade pip \
 && pip install --require-hashes --no-deps -r /tmp/requirements.txt \
 && rm /tmp/requirements.txt

# The project itself, installed WITHOUT deps — they came from the lock above.
# Copied after the dependency layer so editing app code doesn't re-resolve.
# `[tool.setuptools] packages = ["app"]` means the package dir must exist at
# install time, hence the COPY before it.
COPY app ./app
RUN pip install --no-deps -e .

COPY . .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
