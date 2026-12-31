# Backup and restore

## What is backed up
Each run writes three encrypted files into `BACKUP_DIR`:

| File | Holds |
|---|---|
| `smly-<time>-<run>-default.dump.enc` | the main database |
| `smly-<time>-<run>-archive.dump.enc` | the archive database (old gate records) |
| `smly-<time>-<run>-files.tar.enc` | everything under `PRIVATE_MEDIA_ROOT` |

Redis is not backed up. The `.env` file is not backed up either: see below.

## Set up
1. Install the PostgreSQL client tools, same major version as the server or newer.
2. Make a key:
   `python -c "import os,base64;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"`
3. Set `BACKUP_DIR` (a separate disk or cloud mount, not inside the uploads folder) and
   `BACKUP_KEY`. `BACKUP_KEEP` defaults to 30. Set `PG_BIN_DIR` if the tools are not on the PATH.
4. Run a Celery worker and exactly one beat. The backup starts at 02:30 India time.
5. Make one now: `python manage.py backup`.

**Keep a copy of `BACKUP_KEY` somewhere other than this server.** Without it no backup opens.
Keep `SECRET_KEY` and `PAYMENT_ENCRYPTION_KEY` with it: saved gateway and provider passwords in
a restored database can only be read with the same keys.

Each run copies all uploads again, so 30 copies need about 30 times the size of the uploads,
plus the databases.

## Check that it works
`GET /api/v1/system/backup-status/` (RWP). `overdue` is true when nothing has succeeded for
26 hours, `filesMissing` when a kept copy is no longer in the folder, and `keyUsable` is false
for a key that cannot be used. RWP's dashboard carries the same flags under `backup`, which is
how a stopped scheduler shows. The web server has to see `BACKUP_DIR` for `filesMissing`.
A failed run also puts a "Backup failed" message in the RWP admins' inbox.

## Restore
Restore always goes into something empty; it refuses anything else.

1. Stop the web server, the worker and beat.
2. Create empty databases, for example `createdb smly_restored` and `createdb smly_archive_restored`.
3. Restore, with the same `.env` (database server and `BACKUP_KEY`):

       python manage.py restore_backup /path/smly-…-default.dump.enc --into smly_restored
       python manage.py restore_backup /path/smly-…-archive.dump.enc --into smly_archive_restored
       python manage.py restore_backup /path/smly-…-files.tar.enc --into /path/private_media_restored

4. Point `DB_NAME`, `ARCHIVE_DB_NAME` and `PRIVATE_MEDIA_ROOT` at the restored ones.
5. Start the application and sign in. Check a recent bill, a ledger balance and an uploaded file.

Anything entered after the backup was made is lost. Use the three files of one run together.

## Practise
Repeat the restore into spare databases now and then. The test suite restores a fresh backup and
compares row counts, but it cannot prove that your own files, key and server work.

## Change the key
Put the new key first and keep the old one after it: `BACKUP_KEY=new,old`. Drop the old one
once no copy made with it is left.
