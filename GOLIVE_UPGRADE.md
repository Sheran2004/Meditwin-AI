# Upgrading to the go-live build

Adds: referring doctor, billing (price list, invoices, payments, receipts), analyser interface (HL7/ASTM bridge), patient data export and erasure requests, demo data script, and a round of security hardening (see `SECURITY.md`). It also changes some package versions, so both images must be rebuilt.

## 1. Back up first
```powershell
cd C:\Users\asus\Downloads\meditwin-ai
docker compose exec -T db pg_dump -U meditwin -Fc -f /tmp/backup-before-golive.dump meditwin
docker compose cp db:/tmp/backup-before-golive.dump ./backup-before-golive.dump
```
(That file is ignored by git. Do not use `> file.sql` in Windows PowerShell: it saves in an encoding that cannot be restored.)

## 2. Add the files
Extract both zips into the project root (the folder with `backend/` and `frontend/`), choose **overwrite**:
`meditwin-golive-backend-patch.zip`, then `meditwin-golive-frontend-patch.zip`.

Things worth knowing:
* `.gitignore` is replaced by a version that also ignores `backend/app/storage/` (patients' encrypted files), `.env.production`, backups and keys. If you had your own lines in it, re-add them (`git diff .gitignore` shows the change).
* `backend/requirements.txt` has new exact versions and still has no torch lines.
* `frontend/package.json` has new versions (Next.js 15.5.29, axios) and security overrides.
* `docker-compose.yml`, `.env`, `.env.local` are not touched.

## 3. Rebuild (the packages changed, so rebuild both)
```powershell
docker compose up -d --build
docker compose logs backend --tail 30
```
You should see `Running upgrade 0005 -> 0006`. The first frontend build takes a few minutes (it reinstalls packages). Then open `http://localhost:3000` and press `Ctrl+Shift+R`.

## 4. Look at the new screens (admin)
* **Price list**: set a price for CBC and for X-ray chest, Save.
* **Lab settings**: new Invoices and Privacy sections (leave tax at 0).
* **Analysers**, **Billing**, **Privacy requests**: new tabs.
* Reception: new **Billing** tab, and a **Referring doctor** box on orders.
* Lab technician: **Analyser inbox** tab on the worklist.
* Patient: **Bills** tab, and **Your data** on the Privacy page.

## 5. Demo data (optional, for showing the app)
```powershell
docker compose exec backend python -m app.demo_data seed
```
It creates a separate "Demo Diagnostics" laboratory and prints the logins once. It never touches your real lab. Remove it later with `python -m app.demo_data wipe`. Never run it on a live server.

## 6. Run the tests safely (separate database)
```powershell
docker compose exec db createdb -U meditwin meditwin_test
docker compose exec -e DATABASE_URL=postgresql+asyncpg://meditwin:meditwin@db:5432/meditwin_test backend sh -c "alembic upgrade head && pytest -q"
```
Expected: `114 passed`. (The suite refuses to run on a database whose name does not contain "test".) Use your own user and password in the URL if they differ.

## 7. Before real patients
Follow `deploy/GO_LIVE_CHECKLIST.md`. The code is only part of it: a pathologist must confirm the ranges, a lawyer the privacy wording and retention period, and the analyser needs a supervised trial.
