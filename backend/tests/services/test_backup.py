"""Off-platform database backup (`app/services/backup.py`).

The failure this module guards against is a quiet one: a backup that stops
producing output looks identical to a backup that is working, because nothing
5xxs and the app is fine. The gap is discovered on the day a restore is needed.
So the tests here are mostly about *failing loudly* — every path that could
produce a missing or unusable backup must raise rather than return.

No real database, no real R2. `pg_dump` / `pg_restore` / `openssl` are exercised
through the `_run` seam and boto3 through `_upload`.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app.services import backup
from app.services.backup import BackupError


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.config import settings

    for field, value in (
        ("backup_bucket", "clarumen-backups"),
        ("backup_endpoint_url", "https://acct.eu.r2.cloudflarestorage.com"),
        ("backup_access_key", "k"),
        ("backup_secret_key", "s"),
        ("backup_encryption_key", "pass"),
    ):
        monkeypatch.setattr(settings, field, value)


class TestConfiguredGate:
    def test_all_five_are_required(self, monkeypatch, configured) -> None:
        """Every field is load-bearing: a bucket with no endpoint has nowhere to
        go, an endpoint with no key cannot authenticate, and a missing
        encryption key would silently ship an unencrypted dump of every user's
        career history."""
        from app.config import settings

        assert backup.configured() is True
        for field in ("backup_bucket", "backup_endpoint_url", "backup_access_key",
                      "backup_secret_key", "backup_encryption_key"):
            monkeypatch.setattr(settings, field, "")
            assert backup.configured() is False, f"{field} must be required"
            monkeypatch.undo()
            monkeypatch.setattr(settings, "backup_bucket", "clarumen-backups")
            monkeypatch.setattr(settings, "backup_endpoint_url", "https://x")
            monkeypatch.setattr(settings, "backup_access_key", "k")
            monkeypatch.setattr(settings, "backup_secret_key", "s")
            monkeypatch.setattr(settings, "backup_encryption_key", "p")

    def test_unconfigured_returns_none_rather_than_raising(self, monkeypatch) -> None:
        """Not configured is a state, not a failure — it must not page every
        night before setup is finished. /admin/health reports it instead."""
        from app.config import settings

        monkeypatch.setattr(settings, "backup_bucket", "")
        assert backup.run_backup(db_url="postgres://x") is None


class TestFailuresAreLoud:
    def test_missing_binary_is_named_as_an_image_problem(self, monkeypatch) -> None:
        """A missing pg_dump is a build defect, not a transient error — no retry
        fixes it, and the message should say so rather than look like a blip."""
        monkeypatch.setattr(subprocess, "run",
                            lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError()))
        with pytest.raises(BackupError, match="not found in the image"):
            backup._run(["pg_dump"], timeout=1, what="pg_dump")

    def test_nonzero_exit_carries_stderr(self, monkeypatch) -> None:
        """`check=True` alone would lose stderr, turning "the backup broke" into
        an unresolvable ticket."""
        monkeypatch.setattr(
            subprocess, "run",
            lambda *a, **k: subprocess.CompletedProcess(
                a[0], 1, stderr=b"FATAL: password authentication failed"),
        )
        with pytest.raises(BackupError, match="password authentication failed"):
            backup._run(["pg_dump"], timeout=1, what="pg_dump")

    def test_timeout_is_reported_as_a_timeout(self, monkeypatch) -> None:
        """A hung pg_dump must not wedge the cron until the platform kills it."""
        def _hang(*a, **k):
            raise subprocess.TimeoutExpired(cmd="pg_dump", timeout=1)

        monkeypatch.setattr(subprocess, "run", _hang)
        with pytest.raises(BackupError, match="timed out"):
            backup._run(["pg_dump"], timeout=1, what="pg_dump")

    def test_empty_dump_raises(self, monkeypatch, tmp_path: Path, configured) -> None:
        """A zero-byte file is the shape of a dump without being one. Uploading
        it would leave a backup that exists, satisfies any "is there a recent
        object?" check, and restores nothing."""
        monkeypatch.setattr(backup, "_run", lambda *a, **k: None)
        dest = tmp_path / "db.dump"
        dest.write_bytes(b"")
        with pytest.raises(BackupError, match="empty"):
            backup._dump("postgres://x", dest)

    def test_missing_db_url_raises(self, configured) -> None:
        with pytest.raises(BackupError, match="no database URL"):
            backup.run_backup(db_url="")


class TestHappyPath:
    def test_dump_is_verified_before_upload(self, monkeypatch, tmp_path, configured) -> None:
        """`pg_restore --list` runs against the file we just wrote. A file of the
        right shape is not the same as a restorable one, and this is the cheapest
        place to learn the difference — cheaper than during a real restore."""
        calls: list[str] = []

        def fake_run(cmd, *, timeout, what, stdout=None):
            calls.append(what)
            if what == "pg_dump":
                # _dump opens the destination and hands it to _run as stdout.
                Path(stdout.name).write_bytes(b"PGDMP fake")

        monkeypatch.setattr(backup, "_run", fake_run)
        dest = tmp_path / "db.dump"
        backup._dump("postgres://x", dest)
        assert calls == ["pg_dump", "pg_restore --list"], (
            "the dump must be parsed before it is trusted"
        )

    def test_key_is_prefixed_and_timestamped(self, monkeypatch, configured) -> None:
        """The `daily/` prefix is what an R2 lifecycle rule and its matching
        bucket-lock rule target. Losing it would leave objects unmatched by both
        — accumulating forever and unprotected."""
        from datetime import UTC, datetime

        monkeypatch.setattr(backup, "_dump", lambda *a, **k: None)
        monkeypatch.setattr(backup, "_encrypt", lambda src, dest: dest.write_bytes(b"x"))
        uploaded: dict = {}
        monkeypatch.setattr(backup, "_upload",
                            lambda src, key: uploaded.update(key=key))

        key, size = backup.run_backup(
            db_url="postgres://x", now=datetime(2026, 8, 22, 3, 0, 0, tzinfo=UTC))

        assert key == "daily/clarumen-2026-08-22T030000Z.dump.enc"
        assert size == 1, "the encrypted size must come back for the health record"
        assert uploaded["key"] == key

    def test_encryption_runs_before_upload(self, monkeypatch, configured) -> None:
        """Ordering, asserted rather than assumed. Uploading the plaintext dump
        would put every user's full career history in object storage unencrypted
        — and the mistake would be invisible, because the upload succeeds."""
        order: list[str] = []
        monkeypatch.setattr(backup, "_dump", lambda *a, **k: order.append("dump"))
        monkeypatch.setattr(
            backup, "_encrypt",
            lambda src, dest: (order.append("encrypt"), dest.write_bytes(b"x"))[0])
        monkeypatch.setattr(backup, "_upload", lambda src, key: order.append("upload"))

        backup.run_backup(db_url="postgres://x")

        assert order == ["dump", "encrypt", "upload"]


class TestCronIsolation:
    """`run_backup_step` is separate from `run_maintenance` on purpose.

    Two independent reasons, both worth a test: the maintenance sweeps also run
    on the worker path where no backup credentials exist, and a failure in
    either must not take the other down. A cron that bundles them is as fragile
    as its most fragile step.
    """

    def test_backup_failure_does_not_propagate(self, monkeypatch) -> None:
        """The cron must still exit 0 so the sweeps that already ran are not
        reported as a failed job."""
        from app import cron

        monkeypatch.setattr(cron.backup, "run_backup",
                            lambda **_kw: (_ for _ in ()).throw(BackupError("disk full")))
        monkeypatch.setattr("app.services.mailer.send_backup_failure_alert",
                            lambda **_kw: None)
        cron.run_backup_step()  # must not raise

    def test_backup_failure_pages_the_founder(self, monkeypatch) -> None:
        """The whole point. A silent backup failure is indistinguishable from a
        backup that never existed."""
        from app import cron

        sent: list[dict] = []
        monkeypatch.setattr(cron.backup, "run_backup",
                            lambda **_kw: (_ for _ in ()).throw(BackupError("disk full")))
        monkeypatch.setattr("app.services.mailer.send_backup_failure_alert",
                            lambda **kw: sent.append(kw))

        cron.run_backup_step()

        assert len(sent) == 1 and "disk full" in sent[0]["error"]

    def test_a_failed_page_does_not_mask_the_failed_backup(self, monkeypatch, caplog) -> None:
        """If Resend is also down, the backup failure must still reach the log.
        Losing both would make a total failure completely silent."""
        from app import cron

        monkeypatch.setattr(cron.backup, "run_backup",
                            lambda **_kw: (_ for _ in ()).throw(BackupError("disk full")))
        monkeypatch.setattr("app.services.mailer.send_backup_failure_alert",
                            lambda **_kw: (_ for _ in ()).throw(RuntimeError("resend down")))

        with caplog.at_level("ERROR"):
            cron.run_backup_step()

        assert "BACKUP FAILED" in caplog.text
        assert "page could not be sent" in caplog.text

    def test_unconfigured_backup_does_not_page(self, monkeypatch) -> None:
        """Before setup is finished the backup returns None. Paging nightly for
        a feature that is not switched on yet is how alert channels die."""
        from app import cron

        sent: list[dict] = []
        monkeypatch.setattr(cron.backup, "run_backup", lambda **_kw: None)
        monkeypatch.setattr("app.services.mailer.send_backup_failure_alert",
                            lambda **kw: sent.append(kw))

        cron.run_backup_step()

        assert sent == []


class TestEncryptionKeyPlumbing:
    """The passphrase reaches openssl from `settings`, not from inheritance.

    Found by running the real pipeline rather than the mocked one: `_encrypt`
    passes `-pass env:BACKUP_ENCRYPTION_KEY`, and the first version relied on the
    subprocess inheriting `os.environ`. That works in production by coincidence
    — Render sets the variable — and fails anywhere the value came from a `.env`
    file, while `configured()` still reports True because it reads the *setting*.
    Two sources of truth for one secret, diverging silently.

    Every other test in this file mocks `_run`, so none of them could see it.
    """

    def test_key_is_passed_explicitly_not_inherited(self, monkeypatch, tmp_path,
                                                    configured) -> None:
        monkeypatch.delenv("BACKUP_ENCRYPTION_KEY", raising=False)
        captured: dict = {}

        def fake_run(cmd, *, timeout, what, stdout=None, env=None):
            captured["env"] = env
            Path(cmd[cmd.index("-out") + 1]).write_bytes(b"Salted__ciphertext")

        monkeypatch.setattr(backup, "_run", fake_run)
        backup._encrypt(tmp_path / "in", tmp_path / "out")

        assert captured["env"] is not None, "env must be set explicitly"
        assert captured["env"]["BACKUP_ENCRYPTION_KEY"] == "pass", (
            "the value must come from settings, not from the ambient environment"
        )

    def test_passphrase_never_appears_in_argv(self, monkeypatch, tmp_path,
                                              configured) -> None:
        """argv is readable by anything that can run `ps` or read /proc. This key
        protects every user's career history."""
        captured: dict = {}

        def fake_run(cmd, *, timeout, what, stdout=None, env=None):
            captured["cmd"] = cmd
            Path(cmd[cmd.index("-out") + 1]).write_bytes(b"x")

        monkeypatch.setattr(backup, "_run", fake_run)
        backup._encrypt(tmp_path / "in", tmp_path / "out")

        assert "pass" not in captured["cmd"], "passphrase leaked into argv"
        assert "env:BACKUP_ENCRYPTION_KEY" in captured["cmd"]
