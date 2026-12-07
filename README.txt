TrendHunter AI v0.3 — backend-connected MVP scaffold

WHAT IS CONNECTED IN CODE
- OpenAI Responses API: generates an Egyptian-Arabic ad script as structured JSON.
- OpenAI Speech API: generates MP3 narration (configurable model/voice).
- Google Cloud Vertex AI Veo 3.1: starts three 8-second portrait clips, polls operations, downloads clips from Google Cloud Storage, stitches them to 25 seconds with FFmpeg, and overlays the narration when available.
- Flask backend + SQLite: stores anonymous browser session, trial start, daily quota and job status server-side.
- The 10-day trial begins on first successful video enqueue. One video/day is enforced in the backend for the same session.

IMPORTANT — NOT YET A PUBLIC PRODUCTION SAAS
You must add real account authentication (email/OTP/OAuth), durable job queue/worker, object storage for final files, rate limiting, abuse prevention, privacy/terms, billing, and robust per-user quotas before public launch. Current anonymous signed session can be reset by clearing browser cookies; do not market this as tamper-proof user identity. SQLite is suitable for local testing only; use managed PostgreSQL for deployment. Worker thread is an MVP only; use Celery/RQ/Cloud Tasks for production.

PROVIDER ACCESS / COST
- No provider credentials are included. Nothing can generate live until you create your own API accounts, enable billing/access, and configure server secrets.
- OpenAI API key is required for script + voice.
- Google Cloud project with Vertex AI enabled, billing, a Cloud Storage bucket, and service-account credentials (ADC) with Vertex AI + Storage permissions are required for Veo.
- Google Veo 3.1 supports 4, 6 or 8 second clips, so this implementation creates three 8-second clips and trims the combined result to 25 seconds. It is not one single 25-second generation.
- The Google Cloud Veo API output is stored in GCS and downloaded by the backend. Make sure the service account can read/write the configured bucket.
- TTS model is configurable. Check current model availability in your OpenAI project; API availability and billing are separate from ChatGPT subscriptions.

SETUP
1) Install Python 3.12+, FFmpeg, and dependencies:
   pip install -r requirements.txt
2) Copy .env.example to .env and set FLASK_SECRET, OPENAI_API_KEY, GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION, GOOGLE_CLOUD_STORAGE_BUCKET.
3) Set Google Application Default Credentials on the server. For local development, authenticate with gcloud or set GOOGLE_APPLICATION_CREDENTIALS to a service-account JSON file path. Never upload that JSON into the frontend or GitHub.
4) Enable Vertex AI API and Cloud Storage in the Google Cloud project; create the bucket in the selected region.
5) Run: python server.py
6) Open http://localhost:5000

DEPLOY
Dockerfile includes FFmpeg. Deploy as a backend service with persistent storage during testing. For production, move SQLite/jobs/files to managed services. Never deploy the .env file or service-account JSON publicly.

FRONTEND
index.html, style.css, app.js. Frontend only calls same-origin /api endpoints. API keys never appear in browser JavaScript.

NOT INCLUDED YET
- Product-trend data provider/search: no fake product data is shown.
- TikTok auto-publishing: current social links are outbound only.
- Subscription payment integration.
