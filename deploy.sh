#!/usr/bin/env bash
set -euo pipefail

# One-command Google Cloud Run deployment for JustGiftLah.
# Usage (Secret Manager - recommended for open-source repos):
#   PROJECT_ID=your-gcp-project GOOGLE_CLIENT_ID=xxx.apps.googleusercontent.com ./deploy.sh
#
# Quick hackathon mode (env vars from local .env):
#   USE_ENV_VARS=true PROJECT_ID=your-gcp-project ./deploy.sh

SERVICE_NAME="${SERVICE_NAME:-justgiftlah}"
REGION="${REGION:-asia-southeast1}"
PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null || true)}"

if [[ -z "${PROJECT_ID}" ]]; then
  echo "Error: Set PROJECT_ID or run 'gcloud config set project <PROJECT_ID>' first."
  exit 1
fi

echo "Deploying ${SERVICE_NAME} to Cloud Run in project ${PROJECT_ID} (${REGION})..."

if [[ "${USE_ENV_VARS:-false}" == "true" ]]; then
  if [[ -f ".env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source .env
    set +a
  fi

  if [[ -z "${GEMINI_API_KEY:-}" ]]; then
    echo "Error: GEMINI_API_KEY must be set in .env or environment."
    exit 1
  fi

  SESSION_SECRET="${SESSION_SECRET:-$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')}"

  gcloud run deploy "${SERVICE_NAME}" \
    --project "${PROJECT_ID}" \
    --region "${REGION}" \
    --source . \
    --allow-unauthenticated \
    --max-instances 1 \
    --memory 512Mi \
    --set-env-vars "GEMINI_API_KEY=${GEMINI_API_KEY},GOOGLE_CLIENT_ID=${GOOGLE_CLIENT_ID:-},SESSION_SECRET=${SESSION_SECRET},ALLOWED_EMAILS=${ALLOWED_EMAILS:-},GEMINI_MODEL=${GEMINI_MODEL:-gemini-3.5-flash-lite},DEV_BYPASS_AUTH=false"
else
  # Recommended secure mode: pull GEMINI_API_KEY and SESSION_SECRET from Cloud Secret Manager
  gcloud run deploy "${SERVICE_NAME}" \
    --project "${PROJECT_ID}" \
    --region "${REGION}" \
    --source . \
    --allow-unauthenticated \
    --max-instances 1 \
    --memory 512Mi \
    --set-env-vars "GOOGLE_CLIENT_ID=${GOOGLE_CLIENT_ID:-},ALLOWED_EMAILS=${ALLOWED_EMAILS:-},GEMINI_MODEL=${GEMINI_MODEL:-gemini-3.5-flash-lite},DEV_BYPASS_AUTH=false" \
    --set-secrets "GEMINI_API_KEY=gemini-api-key:latest,SESSION_SECRET=giftcue-session-secret:latest"
fi

echo ""
echo "Deployment complete!"
echo "Next step for Sign in with Google:"
echo "  Add the Cloud Run HTTPS URL above to GCP Console -> APIs & Services -> Credentials -> OAuth 2.0 Web Client -> Authorized JavaScript origins."
