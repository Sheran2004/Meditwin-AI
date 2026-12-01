# Go-live checklist

Work top to bottom. Items marked **(you)** cannot be done by software.

## 1. Before the server
- [ ] **(you)** Pathologist / lab in-charge reviews **every reference range and critical limit** and confirms them in Admin > Reference ranges.
- [ ] **(you)** A lawyer writes the privacy notice and consent wording (DPDP Act, 2023) and confirms the **record-retention years** to enter in Admin > Lab settings.
- [ ] **(you)** Decide who is the **grievance officer** (name and e-mail go in Lab settings; patients see them).
- [ ] **(you)** Accountant confirms whether invoices carry tax. Leave tax at 0 until told otherwise.
- [ ] **(you)** Agree a paper downtime procedure with the staff.

## 2. Server and software (see DEPLOY_INDIA.md)
- [ ] Server in an Indian region, firewall open only for 22, 80, 443; SSH keys only; automatic security updates on.
- [ ] `.env.production` filled in: strong `JWT_SECRET_KEY`, a real `FILE_ENCRYPTION_KEY`, SMTP, `REQUIRE_EMAIL_VERIFICATION=true`, `REQUIRE_MFA_STAFF=true`. (The API refuses to start in production without a valid file key, an https address or with SQL logging on.)
- [ ] `docker compose ... up -d --build`, all services healthy, HTTPS works on both addresses.
- [ ] First admin created with `seed_admin ... --platform`, and that admin has switched on two-step verification.
- [ ] **Backup + restore drill passed** (`verify-restore.sh` prints `DRILL OK`). `BACKUP_PASSPHRASE` and `FILE_ENCRYPTION_KEY` stored in a password manager, **not only on the server**.
- [ ] Uptime monitor on `https://api.yourlab.in/health/ready`; `SENTRY_DSN` set; backup dead-man ping (`BACKUP_PING_URL`) set.

## 3. Set up the lab in the app
- [ ] Lab settings: letterhead, signatory, signature, sample prefix, invoice footer, grievance officer, retention years.
- [ ] Reference ranges confirmed. Custom tests added.
- [ ] Price list filled in (Admin > Price list). Print a test invoice and receipt.
- [ ] Staff accounts created; each person has changed their password and set up two-step verification.
- [ ] Print one **draft report** and read it line by line with the pathologist. Scan its QR code with a phone.
- [ ] Reception tried the whole flow once: register, order, label, collect (identity check), scan, enter, release, print, bill, pay.
- [ ] A patient account was created and the patient viewed results, bills, downloaded their data.

## 4. Browser hardening
- [ ] With the app open press F12, click through every screen (including opening a report PDF and an invoice). If the Console shows no `Content-Security-Policy` violations, set `CSP_ENFORCE=1` in `.env.production` and `docker compose ... up -d frontend`.

## 5. Analyser (only when ready)
- [ ] Supervised trial with the analyser vendor present. Compare the first 20 samples with the analyser's own printout. See `integrations/analyser-bridge/README.md`.

## 6. Pilot
- [ ] 2 to 4 weeks in parallel with the lab's existing process. Compare results and reports daily. Do not stop the old process until the numbers agree.

## Never on a live server
- `python -m app.demo_data seed` (demo data is for a separate demo server; the script refuses in production).
- Running the test suite against the live database (it refuses unless the database name contains "test").
- `docker compose down -v` (deletes the database and uploaded files).
