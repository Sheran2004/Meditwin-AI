# Upgrading to the MVP build

Adds: sample barcodes + identity check, report amendments, printable PDF with QR, editable ranges and ~80 tests, forgot password, e-mail confirmation, two-step verification, notifications, multi-lab, production deployment files.

## 1. Back up your current data first (2 minutes)
```powershell
cd C:\Users\asus\Downloads\meditwin-ai
docker compose exec -T db pg_dump -U meditwin -Fc -f /tmp/backup-before-mvp.dump meditwin
docker compose cp db:/tmp/backup-before-mvp.dump ./backup-before-mvp.dump
```
(Use your own database user and name if you changed them in `docker-compose.yml`. Do not use `> file.sql` in Windows PowerShell: it saves the file in an encoding that cannot be restored.)
To restore it later into an empty database: `docker compose exec -T db pg_restore -U meditwin -d meditwin --clean --if-exists /tmp/backup-before-mvp.dump` after copying the file back with `docker compose cp ./backup-before-mvp.dump db:/tmp/`.

## 2. Add the files
Extract the two zips into the project root (the folder with `backend/` and `frontend/`), choose **overwrite**:
1. `meditwin-mvp-backend-patch.zip`
2. `meditwin-mvp-frontend-patch.zip`

`backend/.env` and `frontend/.env.local` are not touched. `backend/requirements.txt` no longer lists torch: the Dockerfile already installs the small CPU build, and pinning it again would pull the multi-gigabyte CUDA build. The optional X-ray AI packages are in `backend/requirements-ai.txt`.

## 3. Rebuild
```powershell
docker compose up -d --build
docker compose logs backend --tail 30
```
You should see `Running upgrade 0004 -> 0005`. The first build is slower because of new packages. Migration 0005 is safe for existing data:
* a **"Default Lab"** is created and every existing user, patient, order and scan is placed in it;
* existing orders get a sample number starting `LEGACY-`; orders already past collection are treated as sample-verified so nothing gets stuck;
* existing accounts count as e-mail confirmed.

## 4. Read e-mail links in development
With no SMTP settings, nothing is mailed. The reset and confirmation links are printed in the backend log:
```powershell
docker compose logs backend --tail 80 | findstr /i "token="
```
To send real e-mail, put `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` in `backend/.env` and run `docker compose restart backend`.

## 5. First things to do as admin
1. **Account and security**: turn on two-step verification (any authenticator app).
2. **Lab settings**: letterhead, signatory, signature (PNG).
3. **Reference ranges**: review, edit, confirm. (Orders show a blue warning until a test's range is confirmed.)
4. Create staff accounts again if needed; reception can now record a patient's mobile number and notification choices.

## 6. 15-minute test of the new features
1. Reception registers a patient (with date of birth) and orders CBC. Open the order as lab tech: **Print tube label**.
2. Try collecting with a wrong name or date of birth: refused. Enter the right ones: collected.
3. Scan/type a wrong barcode: refused. Type the number under the label: accepted. Now results can be entered.
4. Enter Hb 6.5, release (acknowledge critical). **Preview report (draft PDF)** before releasing; **Print report** after.
5. Scan the QR code on the PDF with a phone (or open the link): "Genuine and current".
6. **Amend report** with a reason, change a value, release again: the patient sees "under correction" then the corrected report; the old QR now says "corrected later".
7. Admin > Reference ranges: edit one range, add a custom test, then order it.
8. "Forgot password" on the sign-in page; use the link from the backend log.
9. Create a second lab (platform admin only: Admin > All laboratories) and confirm it cannot see the first lab's patients.

To make your admin a platform admin: `docker compose exec backend python -m app.seed_admin admin@hospital.org "Hospital Admin" "your-password" default --platform`

## 7. Going live
Follow `deploy/DEPLOY_INDIA.md`. Do not skip the "Before the first real patient" checklist.
