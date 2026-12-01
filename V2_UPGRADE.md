# Upgrading to v2 (assistive, no doctor role)

This patch contains **only the new and changed files**, with their real paths. Extract it into your project root
(the folder that contains `backend/`, `frontend/` and `docker-compose.yml`) and choose **overwrite**.

## 0. Keep your working version safe

```powershell
git checkout -b v2-assistive      # do all of this on a branch; main keeps your working demo
```

## 1. Extract and delete

1. Extract `meditwin-v2-patch.zip` into the project root, overwrite when asked.
2. Delete the files that v2 no longer uses (PowerShell, from the project root):

```powershell
Remove-Item -Recurse -Force "backend/app/ai/data", "backend/app/ai/imaging_data", "backend/app/ai/models", "backend/app/ws"
Remove-Item -Force "MediTwin_AI_Architecture.md", "backend/app/ai/imaging_predictor.py", "backend/app/ai/train_imaging_model.py",
  "backend/app/ai/risk_predictor.py", "backend/app/ai/train_risk_models.py", "backend/app/api/v1/risk.py", "backend/app/api/v1/voice.py",
  "backend/app/schemas/risk.py", "backend/app/schemas/voice.py", "backend/app/services/risk_service.py"
Remove-Item -Recurse -Force "frontend/app/(dashboard)/doctor", "frontend/components/risk", "frontend/components/imaging", "frontend/components/voice"
Remove-Item -Force "frontend/components/clinical/ClinicalDecisionSupportPanel.tsx"
```

(Leaving them would not break anything: the new router simply does not import them. They just clutter the repo.)

## 2. Configuration

* `backend/.env`: keep `GROQ_API_KEY`. Compare with the new `backend/.env.example` and add what you want:
  `JWT_SECRET_KEY` (use a long random one; **required, 32+ chars, in production**) and optionally `FILE_ENCRYPTION_KEY`.
* `frontend/.env.local` is unchanged.

## 3. Rebuild and start

```powershell
docker compose down
docker compose up --build
```

The first build is slower (new dependencies). On start, migration `0004` runs automatically. It is safe on your existing database:
it adds new tables/columns, adds the `lab_tech` / `radiology_tech` roles, and normalises role labels to lowercase.

## 4. First steps in the new version

```powershell
docker compose exec backend python -m app.seed_admin admin@hospital.org "Hospital Admin" "Str0ng-Passw0rd"
```

Sign in as admin → **Staff and users** → create a lab technician, a radiology technician, a nurse and a receptionist.
Each gets a one-time temporary password and must set their own at first login.

## What happens to your existing data

| Existing data | In v2 |
|---|---|
| Patient accounts, profiles, vitals, alerts | Kept. Old vitals simply show "Not scored" for NEWS2. |
| **AI consent** | Existing patients have **no AI consent** until they tick it in *Privacy* (or reception records it). Without it, AI features are blocked for them. |
| Doctor accounts | Cannot sign in ("role retired"). An admin can convert one to a staff role (e.g. nurse) in *Staff and users*. |
| Reports uploaded in v1 | Their text analysis stays visible; the original files were stored unencrypted in v1 and are not served any more (the app shows a clear "no longer available" message). Re-upload to get encrypted storage. |
| Heart / diabetes risk models, voice assistant, symptom-based decision support | Removed on purpose (they were built for doctors). |

## Run the tests (optional, recommended before demoing)

```powershell
docker compose exec backend sh -c "pytest -q"
```

(They create their own users with random e-mail addresses in the same database; they do not touch your real accounts.)

## Smoke-test the AI chest X-ray second look (optional)

```powershell
docker compose exec backend python scripts/try_xray_ai.py /path/inside/container/chest.png
```

First run downloads the pretrained weights. This feature could not be executed in the development sandbox, so run it once yourself.
