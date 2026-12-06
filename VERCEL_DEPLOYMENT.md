# Vercel deployment notes

## Startup failure diagnosis
The code had two deployment hazards: `main.py` creates `uploads/` beside the application during import (the Vercel bundle is read-only), and FastAPI lifespan calls `init_db()` against a SQLite file located in that deployment bundle. Either can prevent function initialization. The error page alone does not provide the runtime traceback, so the exact exception for the reported request ID cannot be proven without Vercel runtime logs.

`api/index.py` supplies the Python ASGI entrypoint and redirects the old upload directory creation to `/tmp` to avoid an import-time read-only filesystem error. The application still requires persistent services for production data.

## Required Vercel environment
- `DATABASE_URL`: managed PostgreSQL connection string (SSL-enabled; use provider's serverless/pooler URL if available).
- `THUNDER_CLAP_SECRET`: stable random secret of at least 32 bytes.
- `THUNDER_CLAP_BOSS_PASSWORD`: private Boss Mode password.
- `THUNDER_CLAP_COOKIE_SECURE=1`.
- `S3_BUCKET`: object-storage bucket name.
- `S3_ENDPOINT_URL`: S3 endpoint (for AWS, omit; for R2/compatible storage, provider endpoint).
- `S3_REGION`: region/provider region.
- `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY`: storage credentials.

PostgreSQL selection is automatic when DATABASE_URL is set. SQLite remains the local-development default and is not suitable for persistent Vercel user data.

## Data migration
Back up the existing `thunder_clap.db` and its `uploads/` data before migration. Install the requirements, then run:

```sh
DATABASE_URL='your-postgres-url' python scripts/migrate_sqlite_to_postgres.py ./thunder_clap.db
```

The migration is opt-in, uses conflict-safe inserts, does not alter or delete the source database, and can be re-run without duplicating existing primary keys. Do not remove the original database until you have verified row counts and a separate backup.

Existing local upload files must separately be copied to the configured object store using the original filenames as object keys; database records reference those names. Runtime integration requires the object-storage credentials above. Vercel's `/tmp` is only temporary and is not durable.

## Local verification
```sh
python -m pip install -r requirements.txt
THUNDER_CLAP_SECRET='local-random-secret' python -m uvicorn main:app --reload
```
For PostgreSQL verification set DATABASE_URL to a disposable database and visit `/health`. No claim of live database, storage, or Vercel deployment configuration is made until those provider credentials are configured.
