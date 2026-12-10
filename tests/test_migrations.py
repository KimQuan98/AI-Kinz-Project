"""studio.db migrations: fresh install, idempotence, atomicity, integrity constraints."""
import shutil
import sqlite3
import uuid

import pytest

from studio_api import db


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "studio.db")
    db.migrate(c)
    yield c
    c.close()


def _id():
    return uuid.uuid4().hex


def _project(c, owner, pid=None):
    pid = pid or _id()
    now = db.utcnow()
    c.execute("INSERT INTO projects(id, owner_user_id, name, kind, created_at, updated_at)"
              " VALUES (?,?,?,?,?,?)", (pid, owner, "P", "image", now, now))
    return pid


def _media(c, owner, pid, rel=None):
    mid = _id()
    c.execute("INSERT INTO media_assets(id, owner_user_id, project_id, role, media_type,"
              " storage_relpath, size_bytes, created_at) VALUES (?,?,?,?,?,?,?,?)",
              (mid, owner, pid, "original", "image", rel or f"media/{owner}/{mid}.png", 10, db.utcnow()))
    return mid


def test_fresh_migration_and_pragmas(tmp_path):
    c = db.connect(tmp_path / "s.db")
    assert db.migrate(c) == [1, 2, 3, 4, 5, 6, 7, 8]
    assert db.schema_version(c) == 8
    assert c.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert c.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"projects", "media_assets", "versions", "jobs", "job_inputs",
            "job_events", "user_settings", "schema_migrations", "image_analyses",
            "sequences", "sequence_revisions", "sequence_media", "media_derivatives",
            "video_analyses", "transcripts", "renders", "cut_plans"} <= tables
    assert {"result_json", "dismissed_at"} <= {r[1] for r in c.execute("PRAGMA table_info(jobs)")}
    assert "deleted_at" in {r[1] for r in c.execute("PRAGMA table_info(versions)")}
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []


def test_migration_twice_is_safe(conn):
    assert db.migrate(conn) == []
    assert db.schema_version(conn) == 8


def test_failed_migration_is_rolled_back(tmp_path, monkeypatch):
    mig = tmp_path / "migs"
    mig.mkdir()
    shutil.copy(db.MIGRATIONS_DIR / "0001_initial.sql", mig / "0001_initial.sql")
    (mig / "0002_broken.sql").write_text(
        "CREATE TABLE half_done (id INTEGER);\nTHIS IS NOT SQL;\n", encoding="utf-8")
    monkeypatch.setattr(db, "MIGRATIONS_DIR", mig)
    c = db.connect(tmp_path / "s.db")
    with pytest.raises(sqlite3.Error):
        db.migrate(c)
    assert db.schema_version(c) == 1
    assert c.execute("SELECT name FROM sqlite_master WHERE name='half_done'").fetchone() is None


def test_cross_owner_media_reference_blocked(conn):
    pid = _project(conn, 1)
    with pytest.raises(sqlite3.IntegrityError):
        _media(conn, 2, pid)


def test_cross_owner_job_input_blocked(conn):
    pid = _project(conn, 1)
    mid = _media(conn, 1, pid)
    jid, now = _id(), db.utcnow()
    conn.execute("INSERT INTO jobs(id, owner_user_id, project_id, type, status, created_at, updated_at)"
                 " VALUES (?,?,?,?,?,?,?)", (jid, 2, None, "t", "queued", now, now))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO job_inputs(job_id, position, media_id, owner_user_id) VALUES (?,?,?,?)",
                     (jid, 0, mid, 2))


def test_cross_owner_version_and_cover_blocked(conn):
    pa, pb = _project(conn, 1), _project(conn, 2)
    ma = _media(conn, 1, pa)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO versions(id, owner_user_id, project_id, source_media_id, created_at)"
                     " VALUES (?,?,?,?,?)", (_id(), 2, pb, ma, db.utcnow()))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE projects SET cover_media_id=? WHERE id=?", (ma, pb))


@pytest.mark.parametrize("sql,args", [
    ("UPDATE jobs SET progress=101", ()),
    ("UPDATE jobs SET progress=-1", ()),
    ("UPDATE jobs SET status='done'", ()),
])
def test_job_check_constraints(conn, sql, args):
    now = db.utcnow()
    conn.execute("INSERT INTO jobs(id, owner_user_id, type, status, created_at, updated_at)"
                 " VALUES (?,?,?,?,?,?)", (_id(), 1, "t", "queued", now, now))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, args)


def test_media_constraints(conn):
    pid = _project(conn, 1)
    _media(conn, 1, pid, rel="media/1/same.png")
    with pytest.raises(sqlite3.IntegrityError):          # unique storage path
        _media(conn, 1, pid, rel="media/1/same.png")
    with pytest.raises(sqlite3.IntegrityError):          # negative size
        conn.execute("INSERT INTO media_assets(id, owner_user_id, project_id, role, media_type,"
                     " storage_relpath, size_bytes, created_at) VALUES (?,?,?,?,?,?,?,?)",
                     (_id(), 1, pid, "original", "image", "media/1/n.png", -1, db.utcnow()))
    with pytest.raises(sqlite3.IntegrityError):          # invalid media type
        conn.execute("INSERT INTO media_assets(id, owner_user_id, project_id, role, media_type,"
                     " storage_relpath, size_bytes, created_at) VALUES (?,?,?,?,?,?,?,?)",
                     (_id(), 1, pid, "original", "document", "media/1/d.pdf", 1, db.utcnow()))


def test_0008_dismisses_the_older_attempts_of_deleted_renders(tmp_path, monkeypatch):
    """Renders deleted under 0007 left their older attempts (retry_of_job_id chain) undismissed:
    0008 marks every finished older attempt of a dismissed render, and nothing else."""
    mig = tmp_path / "migs"
    mig.mkdir()
    for p in sorted(db.MIGRATIONS_DIR.glob("000[1-7]_*.sql")):
        shutil.copy(p, mig / p.name)
    monkeypatch.setattr(db, "MIGRATIONS_DIR", mig)
    c = db.connect(tmp_path / "s.db")
    assert db.migrate(c) == [1, 2, 3, 4, 5, 6, 7]
    now = db.utcnow()

    def job(owner, pid, status="cancelled", parent=None, dismissed=None, type_="video.render"):
        jid = _id()
        c.execute("INSERT INTO jobs(id, owner_user_id, project_id, type, status, retry_of_job_id, dismissed_at,"
                  " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                  (jid, owner, pid, type_, status, parent, dismissed, now, now))
        return jid
    p3, p4 = _project(c, 3), _project(c, 4)
    a = job(3, p3, "failed")                                 # a <- b <- c, c deleted under 0007
    b = job(3, p3, "cancelled", a)
    cc = job(3, p3, "interrupted", b, dismissed=now)
    x = job(3, p3, "failed")                                 # x <- y, y still listed: untouched
    y = job(3, p3, "cancelled", x)
    lone = job(3, p3, "cancelled")                           # an ordinary render: untouched
    o1 = job(4, p4, "failed")                                # another owner's chain, deleted: its own
    o2 = job(4, p4, "failed", o1, dismissed=now)
    monkeypatch.undo()
    assert db.migrate(c) == [8]
    got = {r["id"]: r["dismissed_at"] for r in c.execute("SELECT id, dismissed_at FROM jobs")}
    assert all(got[j] for j in (a, b, cc, o1, o2))
    assert not any(got[j] for j in (x, y, lone))
    assert got[cc] == now and got[o2] == now                 # already deleted: unchanged


def test_upgrade_from_phase1_database(tmp_path, monkeypatch):
    """A Phase 1 database (schema 1, with data) upgrades to the latest schema without loss."""
    mig = tmp_path / "migs"
    mig.mkdir()
    shutil.copy(db.MIGRATIONS_DIR / "0001_initial.sql", mig / "0001_initial.sql")
    monkeypatch.setattr(db, "MIGRATIONS_DIR", mig)
    c = db.connect(tmp_path / "s.db")
    assert db.migrate(c) == [1]
    pid = _project(c, 3)
    mid = _media(c, 3, pid)
    monkeypatch.undo()
    assert db.migrate(c) == [2, 3, 4, 5, 6, 7, 8]
    assert c.execute("SELECT id FROM media_assets WHERE id=?", (mid,)).fetchone()
    c.execute("INSERT INTO image_analyses(id, owner_user_id, media_id, analyzer_version, result_json,"
              " created_at) VALUES (?,?,?,?,?,?)", (_id(), 3, mid, 1, "{}", db.utcnow()))
    with pytest.raises(sqlite3.IntegrityError):      # cross-owner analysis row
        c.execute("INSERT INTO image_analyses(id, owner_user_id, media_id, analyzer_version,"
                  " result_json, created_at) VALUES (?,?,?,?,?,?)", (_id(), 4, mid, 2, "{}", db.utcnow()))
