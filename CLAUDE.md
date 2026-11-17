# CLAUDE.md — Image Processing Web App

Guidance for working in this repository. Read `ARCHITECTURE_PRD.md`, `PROGRESS.md`,
`DEPLOYMENT.md`, and `CHANGELOG.md` for product history and deployment steps.

## What this is

A full-stack image-processing app:

- **Client** (`client/`): React 19 + Vite + TypeScript + Tailwind 4, deployed on Vercel.
- **Server** (`server/`): FastAPI + SQLAlchemy async + PostgreSQL, deployed as a Docker web service on Render.
- **Storage**: pluggable (`local`, `s3`, `cloudinary`). Production uses **Cloudinary** (`raw`, `private` assets) because Render free-tier disks are ephemeral.
- **Auth**: Google OAuth PKCE → backend-issued JWT in `localStorage` (`token`, `user`); every API request except health/login sends `Authorization: Bearer <token>`.

## Repository layout

```text
client/
  src/App.tsx                 routes + providers
  src/pages/Home.tsx          upload → process → preview flow
  src/pages/Login.tsx         Google sign-in (pings /health first)
  src/contexts/AuthContext.tsx  token exchange, /auth/me, logout
  src/lib/api.ts              shared axios instance (JWT + error interceptors)
  src/lib/upload.ts           smartUpload / regularUpload / chunkedUpload
  src/lib/env.ts              all VITE_* reads and localhost fallbacks
  src/lib/oauth.ts            PKCE helpers + sessionStorage keys
  src/components/UploadProgress.tsx  progress + inline upload error display
  vercel.json                 SPA rewrite; intentionally does NOT proxy /api
server/
  main.py                     app, CORS, security headers, exception handlers
  app/api/router.py           /api/v1 router (auth, images, upload, history)
  app/api/deps.py             get_current_user (HTTPBearer) + get_db
  app/core/config.py          all settings, URL normalization, CORS guard
  app/core/exceptions.py      AppError + handlers (CORS-aware error responses)
  app/services/               upload, image processing, validation
  app/storage/                local / s3 / cloudinary providers + factory
  Dockerfile                  alembic upgrade head && uvicorn main:app
render.yaml                   backend blueprint (secrets are sync: false)
```

## Commands

Server (from `server/`):

```powershell
uv run fastapi dev main.py      # dev API on :8000
uv run pytest -q                # test suite
uv run alembic upgrade head     # migrations (Docker CMD runs this)
```

Client (from `client/`):

```powershell
pnpm dev
pnpm build
pnpm typecheck
pnpm lint
```

Note: `pnpm typecheck` is clean; `pnpm lint` currently reports pre-existing
React Compiler / react-refresh rule violations in several components
(`OperationCard.tsx`, `Toast.tsx`, `UploadProgress.tsx`, `ui/button.tsx`,
`AuthContext.tsx`, `Home.tsx`). They are not related to the upload fix.

## Key flows

1. **Upload** (`POST /api/v1/upload`, multipart field `files`): validation →
   checksum dedupe → `storage.save` → `Image` row. Per-file validation errors are
   returned inside a 200 response as `status: "error"`; storage failures raise
   `AppError` **502 STORAGE_UNAVAILABLE**.
2. **Process** (`POST /api/v1/images/process`, multipart field `file`): transforms
   bytes → `_persist_result` writes to storage and creates `Job` + `Variant` →
   returns raw image/PDF/ZIP bytes with `Content-Disposition`.
3. **History** (`/api/v1/history`): lists jobs; preview/download stream bytes via
   `storage.load`, which raises `KeyError` for missing assets.

## Configuration

Server env (`server/.env` locally, Render dashboard in production):
`SECRET_KEY`, `DATABASE_URL`, `ALLOWED_ORIGINS`, `FRONTEND_URL`,
`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `STORAGE_PROVIDER=cloudinary`,
`CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`,
`CLOUDINARY_FOLDER` (default `image-processing`),
`CLOUDINARY_DELIVERY_TYPE` (default `private`), `MAX_UPLOAD_SIZE_MB=25`.

Client build env (must exist **before** `pnpm build`; Vite inlines them):
`VITE_API_URL`, `VITE_GOOGLE_CLIENT_ID`, `VITE_GOOGLE_REDIRECT_URI`,
`VITE_MAX_UPLOAD_SIZE_MB`. All reads are centralized in `client/src/lib/env.ts`.

Invariants worth preserving:

- `ALLOWED_ORIGINS` must contain the deployed Vercel origin. Wildcard `*` makes
  the app refuse to boot (`assert_safe_cors_origins`). `FRONTEND_URL` is also
  required for the OAuth `redirect_uri` check.
- `MAX_UPLOAD_SIZE_MB` and `VITE_MAX_UPLOAD_SIZE_MB` must match.
- CORS uses `allow_credentials=False` (Bearer auth); the client must not send
  `withCredentials`.
- Do not pin `Content-Type` on the shared axios instance or override it to
  `multipart/form-data` for FormData requests. Doing so either makes axios
  JSON-stringify the FormData or drops the multipart boundary.

## Troubleshooting: browser shows "Network Error" on upload

Axios reports `ERR_NETWORK` whenever the XHR never yields a readable HTTP
response. Check in this order:

1. **Server-side 500 without CORS headers.** Starlette installs the `Exception`
   handler on `ServerErrorMiddleware`, which wraps `CORSMiddleware`; a raw 500
   bypasses CORS and the browser calls it a network error. `app/core/exceptions.py`
   now adds `Access-Control-Allow-Origin` to every error response. Keep that when
   editing handlers/middleware.
2. **Storage failure.** Cloudinary timeouts/failures in `storage.save` are
   converted to a readable 502 `STORAGE_UNAVAILABLE` in
   `app/services/upload.py:314` and `app/api/routes/images.py:55`. Check Render
   logs for `upload_storage_failed` / `Cloudinary upload failed`.
   Note: `cloudinary.uploader.upload_large` calls `.read()` on its input and
   treats raw `bytes` as a file path (`FileNotFoundError`). `storage.save` wraps
   the bytes in a named `BytesIO`; keep that wrapper when editing the provider.
3. **Wrong client API URL.** If `VITE_API_URL` is missing at build time,
   `client/src/lib/env.ts` falls back to `http://127.0.0.1:8000`, which an HTTPS
   Vercel page cannot reach (mixed content / connection refused). Vercel env
   vars are build-time only; redeploy after changing them.
4. **CORS origin mismatch.** Confirm `ALLOWED_ORIGINS` contains the exact Vercel
   origin (scheme + host, no trailing slash) and check the startup log line
   `Allowed CORS origins: ...`.
5. **Cold start.** Render free sleeps after ~15 min; the first request takes
   30–50s. The client timeout is 120s specifically to allow this.
6. **Cloudinary download path.** `CloudinaryStorageProvider.load` uses the Admin
   API `resource()` to resolve `secure_url` and fetches it with basic auth —
   `cloudinary.api.download` does not exist in current SDK versions.

## Style notes

- Backend: async endpoints, `AppError` for expected failures, structured logging,
  no secrets in code or repo (Render/Vercel env only).
- Frontend: keep all `VITE_*` access in `lib/env.ts`; new operations are added as
  processors in `server/app/services/processors/` and registered in `registry.py`.
- Do not commit generated `client/dist`, `server/data`, or `.env` files.
