# Post-M8 plan D: a backup of studio.db before every migration

Status: **PLAN ONLY, for the owner's review.** No code, no schema change and no test change until the owner approves this plan. Branch `post-m8/plans`, from `1b09627`; merged only after M8 is formally accepted.

## 1. The gap

`docs/SECURITY.md`, "Known remaining risks" (Q14): no backup is made before a migration. `studio_api/db.py::migrate()` runs each pending migration in its own `BEGIN IMMEDIATE` transaction and rolls back on an exception, so a migration that *fails* leaves the database as it was. A migration that *succeeds* but writes wrong data has nothing to go back to.

How migrations run today (`1b09627`):

- `web_server.py` imports `studio_api.init_studio`, which opens `~/.aikinz/studio.db` (or `AIKINZ_DATA_DIR`) and calls `migrate(conn)` before anything else, then the sweeps, then the routes.
- Every connection sets `journal_mode = WAL`, `busy_timeout = 5000` and `foreign_keys = ON`. So recent commits can sit in `studio.db-wal` and not yet be in `studio.db`. Today on the owner's PC `studio.db` is 2.6 MB and `studio.db-wal` is 0.77 MB.
- `migrate()` reads the set of applied versions **once**, before the loop, outside any transaction.
- The single-instance lock (`worker.lock`, `msvcrt.locking`) is taken by the job worker **after** `init_studio` has migrated. Nothing stops two start-ups from migrating at the same time.
- There are migrations `0001`–`0008`. They are SQL only and touch no files under `media/`.

Out of scope:
- `aikinz_users.db` (`auth.py`). It has no versioned migrations, only `CREATE TABLE IF NOT EXISTS`.
- `media/`, `cache/` and `models/`. Migrations never change them.

These are recorded in §10.

## 2. What will be built (after approval)

A function `backup_before_migrate(conn, db_file)` in `studio_api/db.py` (or a new `studio_api/db_backup.py`). It is called by `init_studio` between opening the connection and `migrate()`, under a migration lock (§6). In order:

1. **Decide whether a copy is needed.** It is needed only when:
   - the database already has a `schema_migrations` table with at least one row (a real, earlier database), and
   - at least one migration file is not yet applied.

   A brand-new database, or one with nothing pending, gets no copy. Nothing changes for normal start-ups.
2. **Check the free disk space** (§4). Stop if there isn't enough.
3. **Make the copy** with SQLite's online backup API (§3) into a temporary file in the backup folder.
4. **Verify the copy** (§5). Only then rename it to its final name.
5. **Apply the retention rule** (§7), only after the new copy is verified.
6. **Log one line**: the file name, its size, the schema version it holds and the versions about to be applied.

If any of steps 2–4 fails, the copy is deleted if it was partly written, **no migration runs**, and start-up stops with a clear message (§8). `studio.db` is not touched. A failure in step 5 (retention) is logged as a warning and doesn't stop the start-up: the new copy is already safe.

No new tables or columns. No change to any migration file. No user interface in this plan.

## 3. SQLite WAL consistency

- The copy uses `sqlite3.Connection.backup()`, SQLite's online backup API (`sqlite3_backup_*`), from the same connection that will migrate. This reads the database as SQLite sees it, **including committed pages still in the WAL**. A file copy of `studio.db` alone could miss them, and copying `studio.db`, `-wal` and `-shm` separately can catch them at different moments.
- The copy is taken in one step (`pages=-1`), under the migration lock (§6), before any migration writes, inside one read transaction on the source connection. The live versions and row counts used in §5 are read in that same transaction, so the copy and the numbers it is checked against come from the same snapshot, even if another running Studio writes in the meantime.
- The destination is a fresh file. After the backup, the copy is set to `PRAGMA journal_mode = DELETE`, and the result is checked to be `delete`. The backup copies the source's header, so this isn't assumed. The backup is then a single self-contained `.db` file with no `-wal` or `-shm` to keep with it. That makes restoring it a single-file copy (§9).
- No `wal_checkpoint(TRUNCATE)` on the live database, and no `VACUUM INTO`. Neither is needed for a consistent copy, and both would change the live files before the migration.

## 4. Disk-space failure

- Before copying, it checks the free space with `shutil.disk_usage(backup_dir)`. It needs at least `size(studio.db) + size(studio.db-wal) + 64 MB margin`. The WAL is included because pages committed there will be in the copy.
- If there isn't enough space, it stops before writing anything, with a message that gives the space needed and free, in MB, and the folder.
- If the disk fills **during** the copy or the verification (`OSError`, or `sqlite3.OperationalError` "database or disk is full"), the partial temporary file is deleted, no migration runs, and the same message is shown. The live database isn't affected, because the backup only reads it.
- Disclosure: each copy is the size of the database (about 3.4 MB today). With retention N = 5 (§7), that's at most about 17 MB, growing with the database.

## 5. Backup integrity verification

The copy is accepted only if **all** of the following hold. Each is run on the temporary file, opened read-only (`file:...?mode=ro`, `uri=True`), after the backup connection is closed:

1. `PRAGMA integrity_check` returns exactly `ok`.
2. `PRAGMA foreign_key_check` returns no rows.
3. The `schema_migrations` versions in the copy equal those in the live database, read in the backup's read transaction (§3).
4. For every user table, the row count in the copy equals the live count, read in the backup's read transaction. The tables are listed from `sqlite_master`, not hard-coded.
5. `PRAGMA journal_mode` on the copy reports `delete`.
6. The file is flushed to disk (`os.fsync`) before the rename. The rename is atomic (`os.replace`) from `<name>.tmp` to `<name>.db`.

The SHA-256 of the final file is written into a small sidecar `<name>.json`. That way a later restore can check the file hasn't changed since. The JSON is informational, not a database table.

## 6. Concurrent start-ups and migrations

Today two start-ups (for example a double-click, or a test server and the real one on the same data folder) can both read "version 6 applied" and both try to apply 7. The second then fails, or worse.

The plan:

- **A migration lock file**, `data_dir/migrate.lock`, held with `msvcrt.locking` (the same mechanism as `worker.lock` and the model locks; `fcntl` elsewhere). It is taken **before** the backup decision and held until `migrate()` returns. A second start-up waits for it, up to 120 s with a clear "another AI Kinz Studio is upgrading the database" log line, then stops with a message.
- **Re-read the applied set under the lock.** Because the decision and `migrate()` both run under the lock, the second start-up sees the first one's work and finds nothing pending: no second copy, no second migration.
- As a second guard inside `migrate()`, each migration re-checks `schema_migrations` **inside** its `BEGIN IMMEDIATE` and skips if the version is already there. This changes the code of `migrate()`, not its schema or its result, and existing tests must keep passing unchanged.
- A crashed holder releases the lock when its process ends (Windows releases `msvcrt` byte locks on handle close). A stale lock file therefore can't block start-up.

## 7. Retention

- Backups go in their own folder, `data_dir/backups/db/`, never directly in `backups/`. That folder already holds the owner's own files (today a project zip), which this feature must never touch.
- Name: `studio-v{from:04d}-to-v{to:04d}-{UTC yyyymmddTHHMMSSZ}.db`, plus its `.json`.
- **Keep the newest N = 5** files matching exactly that name pattern, sorted by the timestamp in the name. N is a constant, with a `AIKINZ_DB_BACKUPS_KEEP` override for tests, minimum 1.
- Deletion rules:
  - only files matching the exact pattern in `backups/db/` are ever deleted;
  - the copy just made is never deleted;
  - deletion happens only after the new copy is verified;
  - anything else in that folder is left alone: owner files, `.tmp` leftovers from a crash and files with other names. `.tmp` leftovers older than 1 day are reported in the log, not deleted.
- Migrations are rare (eight in Phases 1–3), so N = 5 covers several releases.

## 8. Permissions and failure messages

- `backups/db/` is created with `mkdir(parents=True, exist_ok=True)` under the data folder. It inherits the user-profile permissions, like `studio.db`. No ACL changes.
- Before copying, it checks that it can write there: it creates and removes a tiny probe file. A `PermissionError`, a read-only folder, or the folder being a file stops the start-up before any migration.
- Read-only database: if `studio.db` itself can't be written, `migrate()` would fail anyway. The backup step reports it first, with the path.
- Start-up stop message, logged and printed to the console:
  `AI Kinz Studio did not upgrade the database: the safety copy could not be made (<reason>). studio.db has not been changed. Free some space / fix the folder permissions at <path> and start again.`
  The server doesn't start in that case. It never runs with a half-upgraded or un-backed-up schema.

## 9. Recovery instructions (to go into docs/SECURITY.md or a new docs/RECOVERY.md)

To return to the database as it was just before an upgrade:

1. Close AI Kinz Studio, so no `python web_server.py` is running.
2. In `~/.aikinz/`, move `studio.db`, `studio.db-wal` and `studio.db-shm` into a new folder, for example `~/.aikinz/backups/replaced-<date>/`. Don't delete them.
3. In `~/.aikinz/backups/db/`, pick the copy to restore. Check its SHA-256 against its `.json`:
   `certutil -hashfile <file> SHA256`.
4. Copy it to `~/.aikinz/studio.db`. It is a single file; there's no `-wal` to copy.
5. Use the **code version that matches the copy** (the "from" version in its name). If newer code starts, it will apply the same migrations again, and make a fresh copy first. That is fine if the migration itself was correct and the data was wrong for another reason. It isn't fine if the migration was the problem.
6. Start Studio and check the projects.

Media files are not in the database and are not part of the copy. Restoring an older database can leave media files the older database doesn't know about. The existing orphan sweep (`sweep_purged`, `sweep_orphan_derivatives`) is not changed by this plan, and the recovery note must say what it does with them.

## 10. Not covered, recorded

- `aikinz_users.db`: no migrations, so no copy. Recorded as a separate open point.
- A general backup feature: a manual "Back up now" button, scheduled copies, or copies of `media/`. Out of scope, as in Q14.
- Automatic restore: none. Restoring is a deliberate owner action (§9).

## 11. Tests (to be written with the implementation)

All use a temporary data folder (`AIKINZ_DATA_DIR`), never `~/.aikinz`:

1. **Copy made:** an existing database with a pending migration gets exactly one verified copy, and then migrates. The copy holds the old version and the old row counts.
2. **WAL content included:** rows committed but still only in the `-wal` are present in the copy.
3. **No copy:** for a brand-new database, and for a database with nothing pending.
4. **Disk space:** the free-space check is patched to report too little. No copy, no migration, the message is shown and `studio.db` is unchanged (SHA-256).
5. **Disk full during the copy:** the copy is patched to raise "database or disk is full". The temporary file is removed and nothing is migrated.
6. **Verification failure:** a copy patched to fail `integrity_check` or the row-count check is never renamed, and nothing is migrated.
7. **Permissions:** `backups/db` is a file, or the probe write is refused. The start-up stops before migrating.
8. **Retention:** with 7 matching copies plus an owner file, a `.tmp` and an oddly named file, exactly the 5 newest matching copies remain. The others are untouched, and the new copy is never deleted.
9. **Concurrency:** two processes start against the same data folder with one pending migration. Exactly one copy is made, the migration is applied once, and both end at the latest version.
10. **Re-check inside migrate():** a version applied between the read and the transaction is skipped, not re-run.
11. **Recovery drill:** restoring a copy by the §9 steps gives back the old version and data.
12. All existing tests in `tests/test_migrations.py` pass unchanged.

## 12. Decisions for the owner

1. Keep N = 5 copies? (Recommended; about 17 MB today.)
2. The concurrency fix in §6 changes `migrate()` itself (a re-check inside the transaction) as well as adding the lock. Accept both, or the lock only?
3. Recovery instructions in `docs/SECURITY.md` (next to Q14), or a new `docs/RECOVERY.md`?
4. `aikinz_users.db`: leave it as a recorded open point (recommended), or include it?

Approval of this plan does not authorise implementation. That needs its own approval, after M8 is accepted.
