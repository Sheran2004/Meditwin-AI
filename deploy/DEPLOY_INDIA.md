# Deploying MediTwin for real users (one server, India region, HTTPS, backups)

This is the plan for a first real lab: one small server, everything in Docker, certificates and backups handled for you.
It is a sound starting point for one lab. It is not a high-availability setup (see "What this does not give you").

## 1. Choose where it runs
Pick a region **in India** so patient data stays in the country, and use a provider that gives you a plain Linux VM:

| Option | Region | Notes |
|---|---|---|
| AWS Lightsail / EC2 | Mumbai (ap-south-1) | Easy, S3 in the same region for backups |
| Azure VM | Central India | Good if your institution already uses Azure |
| Google Cloud | Mumbai (asia-south1) | |
| DigitalOcean | Bangalore (BLR1) | Simple, cheaper |
| E2E Networks, Yotta, Tata IZO | India-based providers | Useful if you want an Indian company as the processor |

**Size:** 2 vCPU, 4 GB RAM, 60 GB SSD is enough to start. **Do not use Render, Vercel or Neon free tiers for real patient data**: none of them has an Indian region and free tiers lose uploaded files on redeploy. They are fine for demos.

## 2. One-time server setup (Ubuntu 24.04)
```bash
sudo apt update && sudo apt -y upgrade
sudo apt -y install unattended-upgrades ufw fail2ban git
sudo ufw allow OpenSSH && sudo ufw allow 80 && sudo ufw allow 443 && sudo ufw enable
curl -fsSL https://get.docker.com | sudo sh && sudo usermod -aG docker $USER      # log out and in again
```
Use SSH keys only (disable password login in `/etc/ssh/sshd_config`). Create two DNS **A records** pointing to the server's IP: `app.yourlab.in` and `api.yourlab.in`.

## 3. Install
```bash
git clone https://github.com/<you>/Meditwin-AI.git && cd Meditwin-AI
cp deploy/.env.production.example .env.production && nano .env.production     # fill in every line you can
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml ps                                     # all "healthy" / "running"
docker compose -f docker-compose.prod.yml exec backend python -m app.seed_admin you@yourlab.in "Your Name" "A-Str0ng-Passphrase" default --platform
```
Open `https://app.yourlab.in`. The first start takes a few minutes (certificates, image build). Then: sign in as that admin → **Account and security** → turn on two-step verification → **Lab settings** (letterhead, signature) → **Reference ranges** (review and confirm) → **Staff and users**.

## 4. Before the first real patient
- [ ] `REQUIRE_EMAIL_VERIFICATION=true` and `REQUIRE_MFA_STAFF=true`, and SMTP tested (use "Forgot password" on your own account).
- [ ] Reference ranges reviewed against your kit inserts **by your pathologist / lab in-charge**, then confirmed in the app.
- [ ] Letterhead, accreditation line (only if you truly hold it) and signature set; print a draft report and read it with the pathologist.
- [ ] A **restore drill** done (section 5).
- [ ] Uptime monitor on `https://api.yourlab.in/health/ready` (UptimeRobot / BetterStack free tier), alerting to your phone.
- [ ] `SENTRY_DSN` set (free tier is fine). The app sends no patient data to Sentry.
- [ ] Privacy notice and consent wording reviewed by a lawyer (see "Legal and clinical" below).
- [ ] The staff know the downtime procedure (paper process) and who to call.

## 5. Backups and the restore drill
The `backup` container makes an **AES-256 encrypted** dump of the database and a copy of the uploaded files every 24 hours, keeps 14 days locally, and, if you fill in the `BACKUP_S3_*` lines, uploads each one to a bucket in your chosen India region (Mumbai S3, or any S3-compatible store). Set `BACKUP_PING_URL` to a healthchecks.io URL to be told when a backup does **not** happen.

- **Keep `BACKUP_PASSPHRASE` somewhere that is not this server** (password manager). Without it a backup cannot be opened; with it on the server only, losing the server loses the backups too.
- Test it now and monthly:
```bash
docker compose -f docker-compose.prod.yml exec backup /scripts/backup.sh
docker compose -f docker-compose.prod.yml exec backup /scripts/verify-restore.sh      # prints "DRILL OK ..." or fails loudly
```
- Real recovery on a new server: install as in section 3, stop the stack, create an empty database, run `restore.sh <db-file> <database>` and unpack the files archive into the `files` volume (see RUNBOOK.md).

## 6. Messages
- **E-mail:** any SMTP provider works. Use a sending domain you control and set SPF/DKIM so mail is not marked as spam.
- **SMS in India:** Twilio SMS to Indian numbers needs DLT registration (sender ID and templates) before it is delivered. Plan for this; it takes days. An Indian SMS gateway would need a small code change.
- **WhatsApp:** needs the WhatsApp Business API through Twilio (or another provider), an approved sender and pre-approved message templates. Until then, e-mail is the reliable channel.
- Messages never contain results, only "your report is ready, sign in".

## 7. Updating
```bash
git pull && docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
```
Migrations run automatically on start. **Take a backup first** (`exec backup /scripts/backup.sh`).

## What this does not give you
- **No automatic failover.** One server means downtime if it fails (the restore drill is how you recover). A managed Postgres with replicas and a second app server is the next step when you have many labs.
- **No object storage for uploads.** Files live on a Docker volume and are backed up with the database.
- **No web application firewall or DDoS protection.** Cloudflare in front of Caddy is a reasonable addition.
- **Rate limiting is per process** (hence one worker).

## Legal and clinical (cannot be solved by software)
- India's Digital Personal Data Protection Act, 2023 applies to health data: consent notice, purpose limits, breach reporting, retention and deletion. Have a lawyer write the privacy policy and consent text.
- Check whether your use makes the software a medical device under Indian rules (CDSCO). It currently positions itself as a workflow tool where a qualified person verifies and releases every result.
- Reference ranges and critical limits are clinical decisions that belong to your pathologist.
- Measure the AI report reader on your own reports (50 to 100 anonymised ones) before relying on it, and keep the human-verification step on.
