# Security notes

MediTwin AI handles health data, so security is part of the design. This lists what is implemented and what is **not**.

## Implemented

**Accounts and sessions**
* bcrypt passwords with a policy (10+ characters, upper, lower, digit, no common passwords). Account lockout after 5 failures (15 min). Rate limits on login, registration, reset, verification and code endpoints.
* Identical responses for unknown e-mail and wrong password, with equalised timing. "Forgot password" answers the same whether or not the address exists.
* Short-lived access tokens; refresh tokens stored server-side, **rotated on every use**, and a replayed token revokes the whole session family. Logout, password change, reset, deactivation and MFA reset revoke sessions.
* **Password reset and e-mail confirmation** use single-use random links (only a hash is stored), valid 30 minutes / 48 hours, and a new request cancels the old link.
* **Two-step verification (TOTP)** with an authenticator app, encrypted secrets, one-time recovery codes, replay protection (a code works once), lockout on repeated wrong codes, and an option to **require it for all staff**. An administrator can reset a lost authenticator.
* Staff accounts cannot self-register; admins create them with a one-time temporary password that must be changed at first sign-in. Public sign-up always creates a patient, in a specific lab.
* The app refuses to start in production with a weak `JWT_SECRET_KEY`.

**Authorisation and isolation**
* Role-checked on every endpoint; patients reach only their own record; reception sees queues but no clinical values; patients see only released results.
* **Multi-lab isolation:** every patient, order, study and user belongs to one lab; queries are scoped to it and another lab's records behave as if they do not exist (tested).
* Sensitive reads and writes are written to an audit log, including identity-check mismatches, barcode mismatches, safety overrides, amendments, range edits and MFA events.

**Clinical integrity**
* Two-identifier patient check at collection and a barcode match before results can be entered.
* A released report is never edited in place: amendments create a new version, keep the old one, and the public QR check marks older printouts as superseded.
* Range edits are recorded with a reason and affect only new results.

**Data protection**
* Uploads (reports, images, signatures) are **encrypted at rest** (Fernet), validated by their real bytes, and served only through authenticated, audited endpoints with `no-store`.
* DICOM patient identifiers are never read or stored. Text sent to the external AI is de-identified first, and AI use requires the patient's consent.
* Notifications contain no results. SMS to emergency contacts contains no readings or names. Sentry (optional) is configured with no personal data and no request bodies.
* Backups are **AES-256 encrypted before they leave the server**, optionally copied to your own bucket, and restore is tested by a drill script.

**Platform**
* Restricted CORS, security headers (nosniff, frame denial, referrer policy, HSTS in production), API docs hidden in production, HTTPS through Caddy in the provided stack, database not exposed outside Docker.

## Added before going live
* **Every route is tested.** Without a login all routes answer 401 except a short named list; refresh and two-step tokens cannot be used as access tokens; a **role-by-route permission matrix** (`tests/auth_matrix.json`) fails the build if any endpoint's access changes unnoticed; no route crashes with an unknown id.
* **Dependencies audited and upgraded:** Pillow, FastAPI/Starlette, python-multipart, Next.js and axios were moved off versions with known advisories; python-jose was replaced by PyJWT with a single fixed algorithm (HS256) and required claims. CI runs `pip-audit` (informational) and `npm audit` (fails on critical).
* **Production refuses to start** without a valid `FILE_ENCRYPTION_KEY`, with a non-https public address, with localhost in CORS, or with SQL logging on (SQL logging prints every value, including password hashes, and is now off unless `SQL_ECHO=true`).
* **Secrets and patients' files stay out of git and images** (`.gitignore`, `.dockerignore`); the production API image runs as a non-root user; the unused Next.js image optimiser is switched off.
* **Money:** exact decimals, row locks and idempotency keys so a balance cannot be taken twice; refunds and voids are administrator-only and audited.
* **Analyser keys** are random, stored only as a hash, revocable, and open nothing except the ingest endpoint; patient identity from analysers is discarded and a machine can never overwrite a released report.
* **Patient rights:** exports need the password again (and the authenticator code), are rate-limited, audited and contain only released results; erasure is administrator-decided against the retention period.
* A **Content-Security-Policy** is sent in report-only mode; enforce it after a click-through shows no violations (see the go-live checklist).

## Known dependency findings (not fixed, with reasons)
* `npm audit` still lists Next.js 15 (moderate) and the PostCSS copy bundled inside it (high). They concern build-time CSS processing of our own files, not anything a visitor can send; the fix is a move to Next.js 16, planned as a separate, tested upgrade.
* `pip-audit` lists only `pip` and `pytest` (tools, not part of the running API).

## Not implemented / known gaps

* Access tokens are kept in `localStorage` (XSS-exposed). Mitigations: short expiry, rotation, MFA, no third-party scripts. A stricter design uses `HttpOnly` cookies with CSRF protection and a Content-Security-Policy.
* The rate limiter is in memory and per process (the production stack runs one worker for that reason).
* No automatic failover, no web application firewall, no object-storage option for uploads.
* The file-encryption key is derived from `JWT_SECRET_KEY` unless `FILE_ENCRYPTION_KEY` is set, and there is no key-rotation tool. Losing that key loses the files.
* De-identification of text sent to the AI is regex-based and best-effort; free text can still hold identifying details.
* The database itself is not encrypted by the application; use encrypted disks or managed Postgres with encryption at rest.
* No external penetration test or certification (DPDP Act readiness, ISO 27001, NABL software requirements) has been done. Do not claim any.

Report vulnerabilities privately to the repository owner.
