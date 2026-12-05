from fundsense.config import Settings, with_user


def test_with_user_swaps_credentials_and_escapes():
    url = "postgresql://owner:secret@db.example.com:5432/fundsense?sslmode=require"
    assert with_user(url, "fundsense_ro", "p@ss/w:rd") == \
        "postgresql://fundsense_ro:p%40ss%2Fw%3Ard@db.example.com:5432/fundsense?sslmode=require"


def test_role_urls_derived_when_unset(monkeypatch):
    for k in ("READONLY_DATABASE_URL", "SQL_DATABASE_URL"):
        monkeypatch.delenv(k, raising=False)
    s = Settings(_env_file=None, database_url="postgresql://o:x@h/db", readonly_password="a", sql_password="b")
    assert s.readonly_database_url == "postgresql://fundsense_ro:a@h/db"
    assert s.sql_database_url == "postgresql://fundsense_sql:b@h/db"


def test_explicit_role_urls_kept():
    s = Settings(_env_file=None, readonly_database_url="postgresql://r:r@h/db", sql_database_url="postgresql://s:s@h/db")
    assert s.readonly_database_url == "postgresql://r:r@h/db"
    assert s.sql_database_url == "postgresql://s:s@h/db"
