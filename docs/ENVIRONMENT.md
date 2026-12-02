# Environment Configuration Reference — CARBONLEDGER AI

All configuration in CarbonLedger AI is read from environment variables via `backend/app/core/config.py` (`pydantic-settings`) and Vite's `import.meta.env` in `frontend/src/lib/constants.ts`.

> **Security Rule**
> Never commit `.env`, `.env.local`, `.env.production`, database credentials, JWT signing keys, or `NEXUS_API_KEY` to Git, Docker image layers, or `VITE_*` frontend variables.

---

## 1. Backend Environment Variables (`backend/.env.example`)

Only variables actually read by `backend/app/core/config.py` are listed below.

### Application & Logging

| Variable | Default | Production Requirement | Purpose |
|---|---|---|---|
| `APP_NAME` | `CarbonLedger AI` | Optional | FastAPI title metadata |
| `APP_VERSION` | `0.1.0` | Optional | Reported by `/api/health` |
| `ENVIRONMENT` | `development` | Must be `production` | Enables JSON `structlog`, disables `/docs`, enforces strict startup validation |
| `DEBUG` | `false` | **Must be `false`** | Enforced at startup in `production`; disables SQLAlchemy echo & debug flags |
| `LOG_LEVEL` | `INFO` | `INFO` or `WARNING` | Stdlib/structlog verbosity |

### Server & CORS

| Variable | Default | Production Requirement | Purpose |
|---|---|---|---|
| `HOST` | `0.0.0.0` | `0.0.0.0` | Bind host for Uvicorn |
| `PORT` | `8000` | Platform `$PORT` or `8000` | Listen port |
| `CORS_ORIGINS` | `http://localhost:5173,http://localhost:3000` | **Explicit origin(s); no `*` or trailing slash** | Comma-separated allowed browser origins (e.g. `https://carbonledger-ai.vercel.app`) |

### Database & Connection Pooling

| Variable | Default | Production Requirement | Purpose |
|---|---|---|---|
| `DATABASE_URL` | `postgresql://carbonledger:carbonledger@localhost:5432/carbonledger` | Managed PostgreSQL URI | Used by SQLAlchemy (`database.py`) and Alembic (`alembic/env.py`) |
| `DB_POOL_SIZE` | `10` | Tune to DB plan limits | Persistent PostgreSQL pool connections (`pool_pre_ping=True`) |
| `DB_MAX_OVERFLOW` | `20` | Tune to DB plan limits | Burst overflow connections above `DB_POOL_SIZE` |
| `DB_POOL_RECYCLE` | `1800` | Seconds (`1800` recommended) | Recycles idle connections before proxy/LB idle timeouts |
| `DB_POOL_TIMEOUT` | `30` | Seconds | Wait timeout before raising pool exhaustion error |

### Authentication & Security

| Variable | Default | Production Requirement | Purpose |
|---|---|---|---|
| `SECRET_KEY` | `CHANGE_ME` | **Required, non-placeholder, >= 32 chars** | Backend fallback symmetric key; rejected at startup in production if weak |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `60` | Positive integer | Session metadata setting |
| `ALGORITHM` | `HS256` | `HS256` | Token algorithm |
| `SUPABASE_JWT_SECRET` | `""` | Required if using HS256 JWTs | Symmetric secret verified by `verify_supabase_jwt()` |
| `SUPABASE_JWT_AUDIENCE` | `authenticated` | Match Supabase JWT `aud` | Enforced JWT audience claim |
| `SUPABASE_JWT_ISSUER` | `""` | Recommended in production | Optional JWT `iss` verification |
| `SUPABASE_JWKS_URL` | `""` | Recommended if using RS256/ES256 | JWKS endpoint cached in memory (`JWKSCache`, TTL 1h) |
| `SUPABASE_URL` | `""` | Optional | Used to derive default JWKS URL (`${SUPABASE_URL}/auth/v1/.well-known/jwks.json`) and health status |
| `SUPABASE_SERVICE_KEY` | `""` | Optional | Reserved server-side Supabase credential |
| `SUPABASE_STORAGE_BUCKET` | `carbonledger-evidence` | Optional | Bucket label |

> **Startup Fail-Safe**: When `ENVIRONMENT=production`, `Settings.validate_production_settings()` fails fast on startup if `DEBUG=true`, `SECRET_KEY` is empty/`CHANGE_ME`/`< 32 chars`, `CORS_ORIGINS` is empty or contains `*`, or none of `SUPABASE_JWT_SECRET`, `SUPABASE_JWKS_URL`, or `SUPABASE_URL` is set.

### Private File Storage

| Variable | Default | Production Requirement | Purpose |
|---|---|---|---|
| `STORAGE_BACKEND` | `local` | `local` | Active storage provider (`LocalStorageBackend` with org-scoped paths & `is_relative_to()` traversal guard) |
| `LOCAL_STORAGE_PATH` | `./uploads` | Persistent disk mount (e.g. `/var/data/uploads` or `/app/uploads`) | Root folder for private evidence, PDF/XLSX artifacts, and audio summaries |
| `MAX_FILE_SIZE_MB` | `50` | Match reverse-proxy body limit (e.g. Nginx `55M`) | Enforced upload limit in `file_validator.py` |

### Nexus AI & Text-to-Speech (Server-Side Only)

| Variable | Default | Production Requirement | Purpose |
|---|---|---|---|
| `NEXUS_API_KEY` | `""` | Secret server-side key (never `VITE_*`) | Bearer key sent only from backend `NexusClient` |
| `NEXUS_BASE_URL` | `https://nexusapi.navigatelabs.ai/v1` | `https://nexusapi.navigatelabs.ai/v1` | OpenAI-compatible gateway URL |
| `NEXUS_EXTRACTION_MODEL` | `nova-micro` | Provider model ID | Primary chat/extraction model (auto-fallback: `nova-micro` -> `mistral-7b-instruct` -> `llama3-8b-instruct`) |
| `NEXUS_NARRATIVE_MODEL` | `""` | Optional model ID | Override model for management narratives; falls back to `NEXUS_EXTRACTION_MODEL` |
| `NEXUS_AUDIO_MODEL` | `whisper-1` | Provider STT model | Model passed by Nexus audio transcription adapter |
| `NEXUS_TTS_MODEL` | `polly-standard` | Provider TTS model | Model used for `/audio/speech` when `TTS_PROVIDER=nexus` |
| `NEXUS_TTS_VOICE` | `Joanna` | Provider voice ID | Voice selection for spoken executive summary |
| `NEXUS_TIMEOUT_SECONDS` | `30.0` | Seconds | HTTP client timeout per attempt |
| `NEXUS_MAX_RETRIES` | `3` | Retry count | Exponential backoff attempts on `429`/`5xx` |
| `TTS_PROVIDER` | `nexus` | `nexus` \| `openai_compatible` \| `disabled` | Selects Nexus TTS, external OpenAI-compatible TTS endpoint, or clean opt-out fallback |
| `TTS_EXTERNAL_URL` | `""` | Required only when `TTS_PROVIDER=openai_compatible` | External TTS HTTP endpoint |
| `TTS_EXTERNAL_API_KEY` | `""` | Required only if `TTS_EXTERNAL_URL` needs auth | Server-side key for external TTS fallback |
| `GEMINI_API_KEY` | `""` | Optional | Checked by `/api/health` (`gemini` service status) |
| `GEMINI_MODEL` | `gemini-1.5-pro` | Optional | Reference metadata |

---

## 2. Frontend Environment Variables (`frontend/.env.example`)

Only build-time public variables prefixed with `VITE_` exist in the React bundle:

| Variable | Development Default | Production Value | Purpose |
|---|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8000` | `https://<your-backend-domain>` (Vercel) or `""` (Docker Nginx `/api` proxy) | Base URL prepended by `buildApiUrl()`. When built for production with `VITE_API_BASE_URL` unset, `constants.ts` uses relative `/api/...` paths so `localhost:8000` never leaks into `dist/`. |
| `VITE_APP_NAME` | `CarbonLedger AI` | `CarbonLedger AI` | Navbar & page title |
| `VITE_APP_VERSION` | `0.1.0` | `0.1.0` | UI footer/version tag |
