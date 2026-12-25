"""`scripts/db_backup.sh` accepts a valid dump of any size, and still refuses a bad one (#452).

`pg_restore --list` closes its input after the table of contents, and `grep -q` closes its own on
the first match. Under `pipefail` either early exit failed a valid dump once more than a pipe
buffer (64 KiB on Linux) was left to write. These tests run the real script. Only `pg_dump` and
`pg_restore` are stand-ins, so no server is needed, and the `pg_restore` one stops reading early
as the real one does.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "db_backup.sh"
_OVER_A_PIPE_BUFFER = 1024 * 1024

_PG_DUMP = """#!/usr/bin/env bash
if [ "$1" = --version ]; then echo "pg_dump stand-in"; else cat "$FAKE_DUMP"; fi
"""
_PG_RESTORE = """#!/usr/bin/env bash
case "$1" in
  --version) echo "pg_restore stand-in" ;;
  --file=/dev/null) cat > /dev/null ;;
  --list) head -c 5 > /dev/null; cat "$FAKE_TOC"; exit "$FAKE_LIST_STATUS" ;;
  *) echo "unexpected: $*" >&2; exit 2 ;;
esac
"""


def _dry_run(
    tmp_path: Path, *, table: str, list_status: int = 0
) -> subprocess.CompletedProcess[str]:
    """Run the script on a large dump whose long table of contents opens with `table`'s rows."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("pg_dump", _PG_DUMP), ("pg_restore", _PG_RESTORE)):
        (bin_dir / name).write_text(body)
        (bin_dir / name).chmod(0o755)
    dump = tmp_path / "dump"
    dump.write_bytes(os.urandom(_OVER_A_PIPE_BUFFER))
    toc = tmp_path / "toc"
    filler = "2; 0 2 TABLE DATA public filler postgres\n"
    toc.write_text(
        f"1; 0 1 TABLE DATA public {table} postgres\n"
        + filler * (_OVER_A_PIPE_BUFFER // len(filler))
    )
    return subprocess.run(
        ["bash", str(_SCRIPT), "--dry-run"],
        env={
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "BACKUP_TMPDIR": str(tmp_path / "out"),
            "DATABASE_URL": "postgresql://unused",
            "FAKE_DUMP": str(dump),
            "FAKE_TOC": str(toc),
            "FAKE_LIST_STATUS": str(list_status),
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def test_a_valid_dump_larger_than_a_pipe_buffer_passes(tmp_path: Path) -> None:
    result = _dry_run(tmp_path, table="alembic_version")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "DRY RUN: would upload" in result.stdout


def test_a_dump_without_the_application_schema_is_refused(tmp_path: Path) -> None:
    """The near-miss name also pins that the match is on the whole table name."""
    result = _dry_run(tmp_path, table="alembic_version_old")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "check 3 failed (TOC)" in result.stdout


def test_a_failed_listing_is_refused_even_when_it_printed_the_entry(tmp_path: Path) -> None:
    """Ignoring `gunzip`'s status must not lose `pg_restore`'s own."""
    result = _dry_run(tmp_path, table="alembic_version", list_status=1)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "check 3 failed (pg_restore --list)" in result.stdout
