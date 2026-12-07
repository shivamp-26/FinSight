from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from sqlalchemy import URL

from app import storage as db


@contextmanager
def audit_database():
    with TemporaryDirectory() as directory:
        url = URL.create("sqlite", database=str(Path(directory) / "audit.sqlite3"))
        engine = db.open_database(url)
        with patch("app.storage.database", return_value=engine):
            try:
                yield engine
            finally:
                engine.dispose()


def new_owner():
    return sha256(db.create_owner()["token"].encode()).hexdigest()
