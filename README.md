# JustGiftLah.
https://justgiftlah-989022754997.asia-southeast1.run.app

**Longitudinal gift intelligence powered by Gemini multimodal input, citation-verified structured JSON, and Google Search Grounding — deployed on Google Cloud Run.**

JustGiftLah solves a real daily-life problem: remembering scattered clues about friends across months (voice memos, WhatsApp screenshots, casual remarks, and reactions to past gifts) so you stop buying generic last-minute gifts.

## What Makes JustGiftLah Different

- **Visibly gets smarter over time**: Built-in **Before (`N1` only) vs. After (`N1–N3` + Past Gift Reaction)** side-by-side comparison shows generic early guesses sharpening into hyper-specific, constraint-verified gift ideas (pre-seeded with **PG** and **Adeline**).
- **Traceable, anti-hallucination reasoning**: Every recommendation returns typed JSON `{ idea, estCost, estTimeToGet, reasoning, sourceNoteRefs[], buyUrl, priceSourceNote }` where:
  - Every `sourceNoteRefs` citation is verified server-side against real database IDs and clickable in the UI to highlight the exact source memory.
  - Every price is checked against your hard budget (`estCost <= maxBudget`) and grounded via **Google Search** with real clickable store links.
  - Every transcribed note or past gift reaction is **editable inline** (`✎`) as a user verification check.
- **Four distinct Gemini capabilities (`gemini-3.5-flash-lite`)**:
  1. **Multimodal Audio Input** — transcribes and extracts structured clues or past-gift reactions from live browser voice memos or uploaded audio clips.
  2. **Multimodal Vision Input** — extracts clues or gift reactions from chat screenshots and item photos.
  3. **Structured JSON Output** (`response_schema`) — enforces typed gift recommendations under hard budget, currency/region (default **SGD · Singapore**), and time-to-buy constraints.
  4. **Google Search Grounding** — finds real buyable links and verified price sources.
- **Google Sign-In & Cloud Run Ready**: Uses Google Identity Services (ID token verified server-side via `google-auth`), `HttpOnly` signed session cookies, optional `ALLOWED_EMAILS` allowlist, non-root `Dockerfile`, and zero secrets in the repository.

## Quick Local Run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install --only-binary cryptography -r requirements.txt
cp .env.example .env
# Add GEMINI_API_KEY (and set DEV_BYPASS_AUTH=true for quick local testing)
./dev.sh
```

Open `http://localhost:8080`. The development server restarts on Python changes and refreshes the browser when files in `app/` or `static/` change.

## Deploy to Google Cloud Run (Continuous Deployment from GitHub)

1. Push this repository to GitHub (`.env` and `*.db` are gitignored — never commit secrets).
2. Open **GCP Console → Cloud Run → Create Service**.
3. Choose **Continuously deploy from a repository** → connect this GitHub repo (`main` branch) → Build Type: **Dockerfile** (`/Dockerfile`).
4. Configure service settings:
   - **Service name**: `justgiftlah`
   - **Region**: `asia-southeast1`
   - **Authentication**: Allow unauthenticated invocations
   - **Max number of instances**: `1` (keeps SQLite demo writes consistent)
5. Under **Containers → Variables & Secrets**, add:
   - `GEMINI_API_KEY` (use **Secret Manager** or Environment Variable)
   - `SESSION_SECRET` (random 32+ char string via Secret Manager or Environment Variable)
   - `GOOGLE_CLIENT_ID` (from GCP Console → APIs & Services → Credentials → OAuth 2.0 Web Client)
   - `GEMINI_MODEL` = `gemini-3.5-flash-lite`
   - `DEV_BYPASS_AUTH` = `false`
6. Click **Create**. Once live, copy the Cloud Run HTTPS URL (`https://justgiftlah-....asia-southeast1.run.app`) and add it to your OAuth 2.0 Web Client's **Authorized JavaScript origins** in GCP Console so **Sign in with Google** works on production.

## License

Released under the [MIT License](LICENSE).
