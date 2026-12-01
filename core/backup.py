"""Export a consistent SQLite snapshot, or restore one to a new file."""

import argparse
import contextlib
import os
import sqlite3
import tempfile
from pathlib import Path


def snapshot(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if not source.is_file():
        raise ValueError(f"Database file missing: {source}")
    if any(Path(str(destination) + suffix).exists() for suffix in ("", "-wal", "-shm", "-journal")):
        raise FileExistsError(f"Choose a new destination: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".cosmic-backup-", dir=destination.parent)
    os.close(fd)
    try:
        with contextlib.closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
            if not src.execute(
                "SELECT 1 FROM sqlite_master WHERE name='settings' AND type='table'"
            ).fetchone():
                raise ValueError("Unrecognized Cosmic database.")
            with contextlib.closing(sqlite3.connect(tmp)) as out:
                src.backup(out)
                if out.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise ValueError("Snapshot failed SQLite integrity checks.")
        os.link(tmp, destination)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("export", "import"))
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(snapshot(args.source, args.destination))


if __name__ == "__main__":
    main()
