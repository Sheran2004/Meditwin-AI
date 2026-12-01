# Runbook: things you will need on a bad day

All commands run in the project folder on the server. `dc` below means `docker compose --env-file .env.production -f docker-compose.prod.yml`.

## Is it up?
```bash
dc ps                          # every service Up; backend and db "healthy"
curl -s https://api.yourlab.in/health/ready
dc logs backend --tail 50
```

## Someone cannot sign in
- **Forgot password:** they use "Forgot password" on the sign-in page. If e-mail is not working, an administrator can use Staff and users > Reset password to issue a temporary password.
- **Locked out after wrong passwords:** wait 15 minutes, or reset their password as above.
- **Lost their phone (two-step verification):** administrator > Staff and users > Reset 2-step. The person signs in with their password and enrols again.
- **The only administrator is locked out:** `dc exec backend python -m app.seed_admin admin@yourlab.in "Name" "New-Passw0rd-Here"` resets that admin's password directly.

## A report was wrong
Lab technician opens the order > **Amend report**, gives the reason, corrects, verifies and releases the new version. The old version is kept; the patient is told it was corrected; the QR code on the old printout now says it was superseded. If a wrong report reached a clinician or patient, follow your laboratory's own corrective-action procedure as well.

## Restore from backup
1. **Practice first** with `exec backup /scripts/verify-restore.sh`.
2. On a replacement server: install (DEPLOY_INDIA.md section 3) but do not seed an admin.
3. Copy the latest `db-*.dump.enc` and `files-*.tar.gz.enc` from the S3 bucket (or `/backups` volume) to the server.
4. Stop the app, restore, restart:
```bash
dc stop backend frontend caddy
dc exec db psql -U $POSTGRES_USER -d postgres -c "DROP DATABASE IF EXISTS $POSTGRES_DB; CREATE DATABASE $POSTGRES_DB;"
docker cp db-YYYYmmdd-HHMMSS.dump.enc $(dc ps -q backup):/tmp/db.enc
dc exec backup /scripts/restore.sh /tmp/db.enc $POSTGRES_DB
# files: decrypt and unpack into the files volume
docker cp files-YYYYmmdd-HHMMSS.tar.gz.enc $(dc ps -q backup):/tmp/files.enc
dc exec backup sh -c 'openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:BACKUP_PASSPHRASE -in /tmp/files.enc | tar -xzf - -C /tmp/restored-files'   # then copy into the files volume
dc up -d
```
Uploaded files are encrypted with `FILE_ENCRYPTION_KEY` (or a key derived from `JWT_SECRET_KEY`). **Keep that value in your password manager too**: without it restored files cannot be opened.

## Rotating secrets
- `JWT_SECRET_KEY`: everyone is signed out; PDF verification codes printed earlier stop validating (set a new one only if it leaked).
- `FILE_ENCRYPTION_KEY`: do not change it once files exist; there is no re-encryption tool yet.

## Disk is filling up
`docker system df`; the `backups` volume keeps 14 days (`BACKUP_KEEP_DAYS`); old images: `docker image prune`.
