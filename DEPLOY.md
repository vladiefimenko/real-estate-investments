# Deploying Axiom for free (Render + Neon)

This puts the whole platform on a public `https://….onrender.com` address at no cost:

* **Render** (free web service) runs the app. `render.yaml` and `Dockerfile.render` package the
  API and the web app into one container, so there is a single URL.
* **Neon** (free PostgreSQL) stores all data. Render's own free database is deleted after 30 days,
  Neon's free tier is not.
* Uploaded documents are stored encrypted **in the database** (`AXIOM_STORAGE_BACKEND=database`),
  because free Render services have no persistent disk.

## 1. Create the database (Neon)

1. Go to <https://neon.tech> and sign up (the **Continue with GitHub** button is easiest).
2. Create a project: any name (e.g. `axiom`), Postgres **16**, region **AWS US West 2 (Oregon)**
   (same region as the Render service).
3. On the project dashboard click **Connect**. Turn **Connection pooling off**, then copy the
   connection string. It looks like
   `postgresql://user:password@ep-xxxx.us-west-2.aws.neon.tech/neondb?sslmode=require`.
   Keep it private: it contains the database password.

## 2. Create the app (Render)

1. Go to <https://render.com> and sign up with **GitHub**.
2. Click **New** → **Blueprint**. Connect your GitHub account if asked and give Render access to
   the `real-estate-investments` repository.
3. Select the repository. Render reads `render.yaml` and shows one service, **axiom** (Free).
4. When it asks for **AXIOM_DATABASE_URL**, paste the Neon connection string from step 1.
5. Click **Deploy Blueprint**. The first build takes about 5–10 minutes.
6. When the service shows **Live**, open its URL (top of the service page), go to `/register` and
   create your workspace.

From then on, every merge to `main` redeploys automatically.

## What to expect on the free tier

* After **15 minutes without visitors** the service goes to sleep. The next visit takes about a
  minute to wake it up; after that it is fast again. Your data is safe in Neon either way.
* One free service fits within Render's monthly free hours even if it never sleeps.
* Neon's free tier includes 0.5 GB of storage, which holds a lot of deals and documents.
* Anyone with the URL can create their own, separate workspace. They cannot see yours.

## Optional settings (Render → service → Environment)

| Variable | Purpose |
|---|---|
| `ANTHROPIC_API_KEY` | Enables AI extraction and the AI analyst. Without it the rule-based fallback is used. |
| `AXIOM_SEED_DEMO_ON_REGISTER=false` | Stop offering the five demo deals to new workspaces. |

Do not change `AXIOM_SECRET_KEY` after the first deploy: it signs logins and encrypts the stored
documents, so changing it would make existing uploads unreadable.

## Database backups

Two independent copies, both stored outside the hosting provider:

1. **Nightly (automatic).** `.github/workflows/db-backup.yml` copies the whole Postgres
   database every night, encrypts it with AES-256, and keeps each copy for 90 days under
   GitHub → Actions → *Nightly database backup* → a run → **Artifacts**.
   One-time setup (GitHub → Settings → Secrets and variables → Actions → New repository secret):
   - `BACKUP_DATABASE_URL`: Railway → Postgres → Variables → `DATABASE_PUBLIC_URL`
     (it must be the `postgres` user: row-level security stops any other role copying every workspace)
   - `BACKUP_PASSWORD`: a long password (12+ characters). Without it a backup cannot be opened.
2. **On demand.** Owners: Settings → Backup → **Download backup** gives a ZIP of the workspace's
   records (JSON) and original uploaded documents.

Also store `AXIOM_SECRET_KEY` (and `AXIOM_STORAGE_ENCRYPTION_KEY`, if set) from Railway → the app
service → Variables in a password manager: uploaded files inside the nightly database copy are
encrypted with it.

### Restoring a nightly backup

```bash
# 1. Unzip the artifact you downloaded, then decrypt it (asks for BACKUP_PASSWORD)
gpg --output axiom.pgdump --decrypt axiom-db-YYYYMMDD-HHMM.pgdump.gpg
# 2. Load it into an EMPTY database (e.g. a new Railway Postgres; use its DATABASE_PUBLIC_URL)
pg_restore --no-owner --dbname "$NEW_DATABASE_URL" axiom.pgdump
```

If the app connects as a separate RLS-bound role (`AXIOM_DB_APP_ROLE`), create that role in the
new database first so its table grants are restored too (otherwise pg_restore only warns about them).

Then point the app's `DATABASE_URL` at the restored database and redeploy. The app's
start script runs `alembic upgrade head`, which is a no-op on an up-to-date copy.
