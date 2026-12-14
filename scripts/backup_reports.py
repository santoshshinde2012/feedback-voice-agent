"""Take a verified SQLite snapshot, including committed WAL data, without overwriting files."""

import argparse
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic


def backup_reports(source: Path, destination: Path) -> None:
    """Publish the copy only after it passes the schema and SQLite integrity checks."""
    if destination.exists():
        raise FileExistsError(destination)
    deadline = monotonic() + 60

    def check_time(_status: int, _remaining: int, _total: int) -> None:
        if monotonic() > deadline:
            raise TimeoutError("Report backup timed out.")

    # A read-only URI avoids creating an empty database when the source path is wrong.
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as original:
        original.execute("SELECT session_id, payload FROM feedback LIMIT 0")
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with TemporaryDirectory(dir=destination.parent) as folder:
            temporary = Path(folder) / "reports.db"
            with closing(sqlite3.connect(temporary)) as snapshot:
                original.backup(snapshot, pages=256, progress=check_time)
                if snapshot.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                    raise ValueError("SQLite integrity check failed.")
            temporary.chmod(0o600)
            # Linking on the same filesystem is atomic and cannot replace an existing name.
            os.link(temporary, destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Existing feedback database")
    parser.add_argument("destination", type=Path, help="New snapshot file on a local filesystem")
    args = parser.parse_args()
    try:
        backup_reports(args.source, args.destination)
    except FileExistsError:
        parser.exit(1, "Destination exists. Choose a new file.\n")
    except (OSError, sqlite3.Error, ValueError) as exc:
        parser.exit(
            1, f"Backup failed ({type(exc).__name__}). Check the database and destination.\n"
        )
    print("Report backup verified.")


if __name__ == "__main__":
    main()
