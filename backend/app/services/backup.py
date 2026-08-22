"""Off-platform database backup — daily `pg_dump` to a locked R2 bucket.

Closes the gap Render's own backups cannot: PITR is 3 days (Hobby workspace)
and lives inside the platform it protects against, so it does not survive
account suspension, a billing lapse, or a regional incident. Render's
downloadable logical backups are kept 7 days and are manual.

**Four failures, and only some are covered here.** Worth stating because the
obvious implementation covers one:

| Scenario                                   | Covered |
|--------------------------------------------|---------|
| Dropped a row an hour ago                   | PITR does this better |
| Render outage / suspension / billing lapse  | yes — different vendor |
| Corruption noticed weeks later              | yes — 56-day retention |
| App credentials leak, attacker deletes both | yes — separate bucket + lock |
| **Cloudflare account lost**                 | **no** — same account as Pages/DNS/artefacts |

The last row is accepted and named rather than solved; at ~1.5 MB a third
vendor does not earn its credential today. The hedge is a periodic manual
download (`docs/20-backup-and-restore.md` §8).

**Why a separate bucket is structural, not hygiene.** R2 has no write-only
token permission — the narrowest grant is "Object Read & Write", which includes
delete. Deletion protection therefore has to come from a bucket lock, and a
lock cannot go on `clarumen-artifacts` because Art. 17 erasure depends on
`delete_prefix` continuing to work there.

**Retention is not enforced here.** R2 lifecycle rules prune; this module only
writes. That is deliberate — with bucket locks in place the backup token
*cannot* delete a locked object, so a prune step here would fail by design. It
also means the job needs no delete capability at all.

Runs from `app.cron`, isolated so a backup failure cannot disturb the retention
sweep and vice versa.
"""

from __future__ import annotations

import logging
import os
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from app.config import settings

log = logging.getLogger(__name__)

# `-Fc` custom format, matching every existing dump so ONE `pg_restore`
# procedure covers all of them. Render's dashboard export is *directory* format
# and is deliberately not interchangeable — see docs/20 §8.
_DUMP_ARGS = ["-Fc", "--no-owner", "--no-privileges"]

# Generous but finite. A hung pg_dump must not wedge the cron forever; the
# database is single-digit MB, so anything approaching this is pathological.
_DUMP_TIMEOUT_S = 600
_ENCRYPT_TIMEOUT_S = 120


class BackupError(RuntimeError):
    """A backup did not complete. Raised loudly — a silent backup failure is
    indistinguishable from a backup that was never scheduled, and both look
    identical until the day you need a restore."""


def configured() -> bool:
    """Whether a backup can actually run. Surfaced on `/admin/health` because
    an unset value degrades this to a log line nobody reads, which is precisely
    the detection-without-notification shape this codebase keeps rediscovering."""
    return bool(
        settings.backup_bucket
        and settings.backup_endpoint_url
        and settings.backup_access_key
        and settings.backup_secret_key
        and settings.backup_encryption_key
    )


def _run(cmd: list[str], *, timeout: int, what: str, stdout=None,
         env: dict[str, str] | None = None) -> None:
    """Run a subprocess, converting any failure into BackupError.

    `check=True` is not enough on its own: the reason a dump failed lives in
    stderr, and losing it turns "the backup broke" into an unresolvable ticket.
    """
    try:
        proc = subprocess.run(
            cmd, stdout=stdout, stderr=subprocess.PIPE, timeout=timeout,
            check=False, env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise BackupError(f"{what} timed out after {timeout}s") from exc
    except FileNotFoundError as exc:
        # The binary is missing from the image. Distinct from a runtime failure:
        # this is a build problem and no retry will fix it.
        raise BackupError(f"{what}: {cmd[0]} not found in the image") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or b"").decode("utf-8", "replace").strip()[:500]
        raise BackupError(f"{what} exited {proc.returncode}: {detail}")


def _dump(db_url: str, dest: Path) -> None:
    with dest.open("wb") as fh:
        _run(["pg_dump", db_url, *_DUMP_ARGS], timeout=_DUMP_TIMEOUT_S,
             what="pg_dump", stdout=fh)
    if dest.stat().st_size == 0:
        raise BackupError("pg_dump produced an empty file")
    # Parse the dump we just wrote. A file of the right shape is not the same as
    # a restorable one, and this is the cheapest place to learn the difference —
    # far cheaper than during an actual restore.
    _run(["pg_restore", "--list", str(dest)], timeout=60, what="pg_restore --list",
         stdout=subprocess.DEVNULL)


def _encrypt(src: Path, dest: Path) -> None:
    """AES-256-CBC via the `openssl` CLI, not `services/crypto.py`.

    crypto.py is the wrong tool three times over: it takes `str` rather than
    bytes, it loads everything into memory, and it derives from
    DATA_ENCRYPTION_KEY — the key the application itself holds, which defeats
    the separation this whole module is built on.

    The CLI is chosen over doing it in Python for one reason: restore. In a
    disaster the decrypt step should be a command anyone can run from any
    machine, not something that needs this repo checked out and importable.
    """
    # The passphrase goes via the environment, never argv — argv is visible to
    # anything that can read /proc or run `ps`, and this key protects every
    # user's career history.
    #
    # Set EXPLICITLY from settings rather than relying on the subprocess
    # inheriting os.environ. It would work in production by coincidence (Render
    # sets BACKUP_ENCRYPTION_KEY, subprocesses inherit the environment) and fail
    # anywhere the value came from a .env file — while `configured()` still
    # reported True, because it reads the setting and openssl read the env var.
    # Two sources of truth for one secret is exactly the kind of gap that only
    # shows up the night it matters.
    _run(
        ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt",
         "-in", str(src), "-out", str(dest),
         "-pass", "env:BACKUP_ENCRYPTION_KEY"],
        timeout=_ENCRYPT_TIMEOUT_S,
        what="openssl enc",
        env={**os.environ, "BACKUP_ENCRYPTION_KEY": settings.backup_encryption_key},
    )
    if dest.stat().st_size == 0:
        raise BackupError("openssl produced an empty file")


def _upload(src: Path, key: str) -> None:
    import boto3

    client = boto3.client(
        "s3",
        endpoint_url=settings.backup_endpoint_url,
        aws_access_key_id=settings.backup_access_key,
        aws_secret_access_key=settings.backup_secret_key,
        region_name="auto",
    )
    client.upload_file(str(src), settings.backup_bucket, key)


def run_backup(*, db_url: str, now: datetime | None = None) -> tuple[str, int] | None:
    """Dump → verify → encrypt → upload. Returns `(object_key, encrypted_bytes)`,
    or None when backups are not configured.

    The size comes back so the caller can persist it: a backup that suddenly
    drops to a fraction of its usual size is a signal no "did a file appear?"
    check can produce.

    Raises BackupError on any failure. The caller is responsible for turning
    that into a notification — see `app.cron`.
    """
    if not configured():
        log.warning(
            "backup: not configured (BACKUP_BUCKET / BACKUP_ENDPOINT_URL / "
            "BACKUP_ACCESS_KEY / BACKUP_SECRET_KEY / BACKUP_ENCRYPTION_KEY) — skipping"
        )
        return None
    if not db_url:
        raise BackupError("no database URL available")

    stamp = (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H%M%SZ")
    # `daily/` prefix so an R2 lifecycle rule and its matching bucket-lock rule
    # can target it. The lock duration MUST equal the retention window: locks
    # take precedence over lifecycle, so a longer lock silently prevents the
    # prune and breaks the 56-day bound the Art. 17 position rests on.
    key = f"daily/clarumen-{stamp}.dump.enc"

    with tempfile.TemporaryDirectory(prefix="clarumen-backup-") as tmp:
        raw = Path(tmp) / "db.dump"
        enc = Path(tmp) / "db.dump.enc"
        _dump(db_url, raw)
        _encrypt(raw, enc)
        size = enc.stat().st_size
        _upload(enc, key)

    log.info("backup: uploaded %s (%d bytes encrypted)", key, size)
    return key, size
