"""Consistent online SQLite backup into a new file. Never overwrites the destination."""
import argparse
import sqlite3
from pathlib import Path
from contextlib import closing


def backup(src,dest):
    src=Path(src).resolve(strict=True)
    dest=Path(dest).resolve()
    if dest.exists():raise FileExistsError(str(dest))
    with closing(sqlite3.connect(src.as_uri()+'?mode=ro',uri=True)) as db:
        dest.parent.mkdir(exist_ok=True,parents=True)
        dest.touch(exist_ok=False)
        try:
            with closing(sqlite3.connect(dest)) as copy:
                db.backup(copy,pages=128)
                if copy.execute("PRAGMA integrity_check").fetchall()!=[('ok',)] or copy.execute("PRAGMA foreign_key_check").fetchall():
                    raise ValueError("Ошибка целостности копии")
                return {t:copy.execute("SELECT count(*) FROM "+t).fetchone()[0]
                        for t in ('dataset','node','observation','run')}
        except Exception:
            dest.unlink(missing_ok=True)
            raise


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('source',type=Path)
    ap.add_argument('target',type=Path)
    a=ap.parse_args()
    print(backup(a.source,a.target))
