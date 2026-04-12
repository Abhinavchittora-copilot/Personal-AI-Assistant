# ═══════════════════════════════════════════════════════════
# Executive Agent — Setup Cloud Scheduler (Cron Jobs)
# Run AFTER deploying to Cloud Run
# ═══════════════════════════════════════════════════════════

# ─── Configuration (update these for your project) ────────
$PROJECT_ID = $env:GCP_PROJECT_ID ?? "your-gcp-project-id"
$REGION = $env:GCP_REGION ?? "us-central1"
$SERVICE_NAME = "executive-agent"
$gcloud = $env:GCLOUD_PATH ?? "gcloud"

Write-Host ""
Write-Host "⏰ Setting up Cloud Scheduler jobs..." -ForegroundColor Cyan
Write-Host ""

# Get the Cloud Run URL
$SERVICE_URL = $env:CLOUD_RUN_URL ?? (& $gcloud run services describe $SERVICE_NAME --region $REGION --format "value(status.url)")
Write-Host "Service URL: $SERVICE_URL" -ForegroundColor Gray

# Create a service account for the scheduler (if not exists)
$SA_NAME = "scheduler-invoker"
$SA_EMAIL = "${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"

Write-Host "Creating service account..." -ForegroundColor Yellow
& $gcloud iam service-accounts create $SA_NAME --display-name "Cloud Scheduler Invoker" 2>$null

# Grant it permission to invoke Cloud Run
& $gcloud run services add-iam-policy-binding $SERVICE_NAME `
    --region $REGION `
    --member "serviceAccount:${SA_EMAIL}" `
    --role "roles/run.invoker"

# ─── Job 1: Morning Briefing (8:00 AM IST = 2:30 AM UTC) ──
Write-Host ""
Write-Host "📅 Creating Morning Briefing job (8:00 AM IST)..." -ForegroundColor Yellow
& $gcloud scheduler jobs create http morning-briefing `
    --schedule "30 2 * * *" `
    --uri "${SERVICE_URL}/cron/morning" `
    --http-method POST `
    --oidc-service-account-email $SA_EMAIL `
    --time-zone "Asia/Kolkata" `
    --location $REGION `
    --attempt-deadline 300s 2>$null

# If job exists, update it
if ($LASTEXITCODE -ne 0) {
    & $gcloud scheduler jobs update http morning-briefing `
        --schedule "0 8 * * *" `
        --uri "${SERVICE_URL}/cron/morning" `
        --http-method POST `
        --oidc-service-account-email $SA_EMAIL `
        --time-zone "Asia/Kolkata" `
        --location $REGION
}

# ─── Job 2: Evening Review (9:00 PM IST) ──────────────────
Write-Host "📅 Creating Evening Review job (9:00 PM IST)..." -ForegroundColor Yellow
& $gcloud scheduler jobs create http evening-review `
    --schedule "0 21 * * *" `
    --uri "${SERVICE_URL}/cron/evening" `
    --http-method POST `
    --oidc-service-account-email $SA_EMAIL `
    --time-zone "Asia/Kolkata" `
    --location $REGION `
    --attempt-deadline 300s 2>$null

if ($LASTEXITCODE -ne 0) {
    & $gcloud scheduler jobs update http evening-review `
        --schedule "0 21 * * *" `
        --uri "${SERVICE_URL}/cron/evening" `
        --http-method POST `
        --oidc-service-account-email $SA_EMAIL `
        --time-zone "Asia/Kolkata" `
        --location $REGION
}

# ─── Job 3: Weekly Review (Monday 9:00 AM IST) ────────────
Write-Host "📅 Creating Weekly Review job (Mon 9:00 AM IST)..." -ForegroundColor Yellow
& $gcloud scheduler jobs create http weekly-review `
    --schedule "0 9 * * 1" `
    --uri "${SERVICE_URL}/cron/weekly" `
    --http-method POST `
    --oidc-service-account-email $SA_EMAIL `
    --time-zone "Asia/Kolkata" `
    --location $REGION `
    --attempt-deadline 300s 2>$null

if ($LASTEXITCODE -ne 0) {
    & $gcloud scheduler jobs update http weekly-review `
        --schedule "0 9 * * 1" `
        --uri "${SERVICE_URL}/cron/weekly" `
        --http-method POST `
        --oidc-service-account-email $SA_EMAIL `
        --time-zone "Asia/Kolkata" `
        --location $REGION
}

Write-Host ""
Write-Host "==================================================" -ForegroundColor Green
Write-Host "  ✅ Scheduler Setup Complete!                    " -ForegroundColor Green
Write-Host "                                                  " -ForegroundColor Green
Write-Host "  📅 Morning Briefing: Daily at 8:00 AM IST      " -ForegroundColor Green
Write-Host "  📅 Evening Review:   Daily at 9:00 PM IST      " -ForegroundColor Green
Write-Host "  📅 Weekly Review:    Monday at 9:00 AM IST     " -ForegroundColor Green
Write-Host "==================================================" -ForegroundColor Green

