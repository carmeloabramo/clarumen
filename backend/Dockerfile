FROM python:3.12-slim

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
        fonts-ibm-plex \
        fonts-lato \
        pandoc \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy app/ alongside pyproject.toml: with `[tool.setuptools] packages = ["app"]`,
# the editable install requires the package directory to exist at install time.
COPY pyproject.toml ./
COPY app ./app
RUN pip install --upgrade pip && pip install -e .

COPY . .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
