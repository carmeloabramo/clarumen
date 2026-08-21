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
    && rm -rf /var/lib/apt/lists/*

# Vendored IBM Plex faces for the plex_ledger template — Debian bookworm has
# no fonts-ibm-plex package, so the OFL TTFs live in backend/fonts/ (see its
# README) and are registered here. Kept above the app COPY so editing code
# doesn't bust this layer. Other templates use the packaged fonts above.
COPY fonts/ibm-plex/*.ttf /usr/share/fonts/truetype/ibm-plex/
RUN fc-cache -f

WORKDIR /app

# Copy app/ alongside pyproject.toml: with `[tool.setuptools] packages = ["app"]`,
# the editable install requires the package directory to exist at install time.
COPY pyproject.toml ./
COPY app ./app
RUN pip install --upgrade pip && pip install -e .

COPY . .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
