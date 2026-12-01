# MediTwin AI

**AI assists. People decide.**

A diagnostics-operations platform where AI does the repetitive work and **the human who is responsible always reviews and approves it**.
It is built for the people who actually run diagnostics, not for doctors: **lab technicians, radiology (X-ray / CT / MRI) technicians, nurses, reception staff and patients**.

> v2 removes the doctor role. A doctor does not need AI to tell them what to think; a lab technician needs help turning an analyser printout into a verified, explained result, a radiology technician needs help avoiding unsafe scans and repeat exposures, a nurse needs help spotting a deteriorating patient, and a patient needs results they can understand.

## Who gets what

| Role | What the AI / rules do for them | What they still decide |
|---|---|---|
| **Lab technician** | Reads values from an analyser report (OCR + LLM), converts units, flags abnormal / **critical** / implausible values, runs **delta checks** against the patient's previous result, calculates eGFR / non-HDL / anaemia pattern, drafts a plain-language explanation (English or Hindi) | Verifies every AI-read value, edits the explanation, acknowledges critical values, **releases** the result |
| **Radiology technician** | Pre-scan **safety screening** (MRI implants, contrast + kidney function, pregnancy, metformin…), automatic **image quality check** (retake before the patient leaves), DICOM handling with PHI stripped, optional **AI second look** on chest X-rays to prioritise review, **radiation dose passport** | Overrides any safety flag (written reason, audited), decides retakes, **releases** the study |
| **Nurse** | **NEWS2** early-warning score on every reading, a ward board sorted by risk, alerts, medication-interaction check | Clinical judgement and escalation |
| **Reception** | Registers patients (with consent), creates lab / imaging orders, sees queues (no clinical details) | — |
| **Patient** | Sees only **released, human-approved** results with explanations, scan preparation instructions in English / Hindi, dose passport, trends, simple self-screening (BMI, BP category, Indian Diabetes Risk Score), can explain an outside lab report, controls AI consent, can delete uploaded reports | Chooses whether AI may process their data |
| **Admin** | Creates staff accounts, resets passwords, live operational analytics, audit log | — |

## What is AI and what is plain rules (important)

| Piece | Technology | Notes |
|---|---|---|
| Normal / low / high / **critical** flags, unit conversion, delta check, eGFR (CKD-EPI 2021), NEWS2, MRI/CT screening, dose estimates, IDRS, BMI/BP categories | **Deterministic rules** (`backend/app/rules`) | Unit-tested. The LLM is never asked whether a value is normal. |
| Reading numbers out of a report; plain-language explanation | **LLM (Groq, `openai/gpt-oss-120b`)** | Receives de-identified text only; everything it writes is a *draft* a human approves. |
| Image quality check | numpy heuristics | Thresholds calibrated on a small public sample; tune on your equipment. |
| Chest X-ray second look | **TorchXRayVision** (pretrained on large public datasets) | Research-grade; prioritisation only; technician-triggered; never shown to patients. |

## Built for real daily use (MVP)

| Need | What MediTwin does |
|---|---|
| Right patient, right sample | Every order gets a numbered **sample label with a barcode**. Collection needs a **two-identifier check** (name and date of birth, typed by the collector). Results cannot be entered until the **tube barcode is scanned and matches**. Mismatches are refused and audited. |
| Mistakes happen | **Amend a released report**: the old version is kept, the patient sees "under correction", and is told again when the corrected version is released. Full version history. |
| Patients carry paper | **Printable report PDF** with your letterhead, authorised signatory, signature image, flags and a **QR code** that opens a public check page ("genuine / corrected later / under correction"). The page shows no results. |
| Every lab has its own ranges | **Edit reference ranges and critical limits** per lab, with reasons and history. Built-in defaults are marked "not confirmed" until the lab in-charge confirms them. About **80 built-in tests**, and labs can **add their own tests**. Edits apply to new results only. |
| Safe access | **Forgot password**, **e-mail confirmation**, **two-step verification** (authenticator app, recovery codes) that can be required for all staff, lockout, token rotation. |
| Patients are told | **E-mail, SMS or WhatsApp** "your report is ready" messages (never containing results), chosen by the patient, with an outcome log. |
| More than one lab | **Multi-lab (tenancy)**: each lab has its own people, patients, orders, ranges and letterhead, and cannot see any other lab. A platform administrator creates labs. |
| Running it | Production Docker stack with **automatic HTTPS**, **encrypted nightly backups**, a **restore drill** script, health checks, optional Sentry, and an **India-region deployment guide** (`deploy/DEPLOY_INDIA.md`, `deploy/RUNBOOK.md`). |

### Added for going live

| Need | What MediTwin does |
|---|---|
| Who asked for the test | **Referring doctor** (free text) on lab and scan orders, shown to staff and printed on the report. |
| Getting paid | **Billing**: a price list per lab, invoices numbered per financial year, discounts with a reason, optional tax, payments (cash, UPI, card, bank), **refunds and voiding by administrators**, invoice and receipt **PDFs** (with the amount in words), and a collections summary. Money is exact decimals; two people cannot take the same balance; a double click cannot take a payment twice. |
| No typing | **Analyser interface (HL7 and ASTM)** through a small **bridge** program in the lab: results are matched to an order by the printed sample number, judged by the same rules as typed results and filed **unverified**. Anything unclear waits in an inbox for a person. |
| Patient rights (DPDP) | A patient can **download a copy of their data** and **ask for erasure**. An administrator decides, with the legal retention period in view: reject, close the account, or erase everything once the period has passed. Invoices are kept, anonymised. |
| Showing it | `python -m app.demo_data seed` fills a **separate demo laboratory** with sample staff, patients, results, bills and more (never your real lab; refuses production). |
| Safe to expose | Every route is checked by a test (login required, token types, a **role-by-route permission matrix**, no crashes); vulnerable dependencies upgraded (Pillow, FastAPI/Starlette, python-multipart, Next.js, axios); PyJWT with one fixed algorithm; production refuses to start with weak settings; non-root production image; `.dockerignore`/`.gitignore` keep secrets and patient files out; a report-only Content-Security-Policy. See `SECURITY.md` and `deploy/GO_LIVE_CHECKLIST.md`. |

## Honest limitations

* **Not a medical device and not clinically validated.** The built-in reference ranges are *typical adult defaults*. Your pathologist must review and confirm them (Admin > Reference ranges) before real use. Nothing here replaces the lab's own validation.
* **The AI report reader has only been tested with a simulated AI response.** Measure it on 50 to 100 of your own anonymised reports before relying on it. Every AI-read value must still be verified by a technician, and that step cannot be skipped.
* **MRI / CT / ultrasound have no AI reading**; the UI says so. The chest X-ray "second look" is optional (`pip install -r backend/requirements-ai.txt`, torch is already in the Docker image), was never run in the development sandbox, and is research-grade prioritisation only.
* **SMS and WhatsApp need provider setup** that software cannot do for you: SMS to Indian numbers needs DLT registration, WhatsApp needs an approved Business sender and templates. E-mail is the dependable channel until then. These providers were not exercised against the real services in development, only with simulated ones.
* **The analyser bridge was tested with simulated analysers** (HL7 and ASTM over TCP, framing, checksums, retries, a full chain through a live API), **not with real hardware or a serial cable**. Every analyser brand has its own habits: do a supervised trial and compare with the analyser's printout. Results are always filed unverified.
* **Billing is not an accounting system.** No GST filing or tax logic beyond one percentage you set, no purchase side, no credit notes beyond refunds. Check tax treatment with your accountant.
* **Erasure is not automatic.** A request is decided by an administrator because medical records and invoices must be kept for legal periods that you must confirm with a lawyer.
* **PDF reports print the English explanation only**; Hindi text is shown in the app (the PDF engine has no Devanagari font bundled).
* **One server, no automatic failover.** Recovery is by restoring a backup. Uploaded files are on a disk volume, not object storage.
* Radiation doses are **typical per-exam estimates**, not measured personal doses.
* No HIPAA / DPDP / NABL certification is claimed. India's DPDP Act, 2023 applies to health data: have a lawyer write the privacy policy and consent text. See `SECURITY.md`.

## Tech stack

Next.js 15 + React 19 + TypeScript + Tailwind · FastAPI + SQLAlchemy 2 (async) + Alembic · PostgreSQL · Groq API · TorchXRayVision (optional) · Tesseract + PyMuPDF (OCR) · pydicom · Twilio (optional SMS) · Docker.

## Run it

```bash
cp backend/.env.example backend/.env          # put your GROQ_API_KEY and a long JWT_SECRET_KEY inside
cp frontend/.env.local.example frontend/.env.local
docker compose up --build                     # migrations run automatically
```

* App: http://localhost:3000 · API docs: http://localhost:8000/api/docs
* Create the first admin: `docker compose exec backend python -m app.seed_admin admin@hospital.org "Hospital Admin" "Str0ng-Passw0rd"`
* Sign in as admin, open **Staff and users**, create a lab technician, radiology technician, nurse and receptionist (a temporary password is shown once; they must change it at first login).
* Patients register themselves at `/register`, or reception registers them (with recorded consent).

### Try the full story (10 minutes)

1. **Reception**: register a patient (tick consent, choose verbal) → create a blood-test order (CBC + KFT) and a chest X-ray order.
2. **Lab technician**: open the order → enter Hb 6.5 g/dL and creatinine 1.9 → see CRITICAL / high flags and eGFR → or upload a report PDF and verify the AI-read values → draft an explanation → edit → release (critical values need acknowledgement).
3. **Radiology technician**: open the X-ray → screening → upload a PNG/DICOM → see the quality check → AI second look → release.
4. **Nurse**: record vitals with low SpO2 / high pulse → NEWS2 appears instantly, the ward board re-sorts, an alert is logged.
5. **Patient** (sign in with the temporary password, set a new one): see released results with explanations and trend, scan instructions in Hindi, dose passport, Privacy → withdraw AI consent.
6. **Admin**: analytics, audit log.

## Tests

The backend has 114 tests that run against a **real PostgreSQL** (not mocks): rules, auth security (lockout, token-reuse detection, password reset, e-mail confirmation, two-step verification with replay protection, rate limiting, role isolation), the lab workflow (identity and barcode checks, amendments, PDF reports and verification), editable ranges and custom tests, notifications, multi-lab isolation, the imaging workflow (including DICOM PHI stripping) and NEWS2 monitoring. The backup and restore scripts were also exercised against a real database.

```bash
cd backend
export DATABASE_URL=postgresql+asyncpg://meditwin:meditwin@localhost:5432/meditwin_test
export JWT_SECRET_KEY=test-secret
alembic upgrade head && pytest -q
```

CI (`.github/workflows/ci.yml`) runs the same against a Postgres service, plus frontend lint and build.

## Deploying

For a real deployment follow `deploy/DEPLOY_INDIA.md` (one server, HTTPS, India region, backups) and keep `deploy/RUNBOOK.md` handy. `render.yaml` is for demos only. In production set `ENVIRONMENT=production`, a random `JWT_SECRET_KEY` of 32+ characters (the app refuses to start otherwise), and ideally your own `FILE_ENCRYPTION_KEY`. Uploaded files live on the server disk: use a persistent disk, otherwise they disappear on redeploy (the app then returns a clear "no longer available" message).

## License

MIT
