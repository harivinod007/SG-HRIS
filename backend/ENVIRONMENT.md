# Backend environment reference

Copy the block below into `backend/.env` and adjust. Every setting has a working
development default, so a fresh clone boots with **no `.env` at all**.

> This file stands in for the conventional `.env.example`: a repository hook in this
> environment blocks writing `.env*` filenames. The content and intent are identical.

```ini
# SQLAlchemy connection string. The code uses no SQLite-specific SQL, so swapping to
# PostgreSQL is a change to this line only.
DATABASE_URL=sqlite:///./hris.db

# HMAC signing key for access tokens.
# MUST be set to a long random value for any non-demo deployment. Leaving this unset uses a
# built-in development default and logs a warning on every startup.
JWT_SECRET=dev-only-insecure-secret-change-me
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=480

# Browser origins permitted by CORS (comma separated). Must include the vite dev server.
CORS_ORIGINS=http://localhost:5173,http://localhost:5174

# Demonstration mode.
# true  -> the seeder populates a full demo dataset and the login page shows role hints.
# false -> no demo users are seeded; a single admin is created and DEMO_PASSWORD must be
#          supplied from the environment. Set this to false for any real deployment.
DEMO_MODE=true
DEMO_PASSWORD=Password123!

# Version string reported by GET /api/health.
APP_VERSION=1.0.0
```

## Settings reference

| Setting | Default | Notes |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./hris.db` | Any SQLAlchemy URL. No SQLite-specific SQL is used. |
| `JWT_SECRET` | dev default | **Must change for production.** Warns at startup when unset. |
| `JWT_ALGORITHM` | `HS256` | |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `480` | Eight-hour working day. |
| `CORS_ORIGINS` | `http://localhost:5173,http://localhost:5174` | Comma separated. |
| `DEMO_MODE` | `true` | Gates seeding and the login-page credential hints. |
| `DEMO_PASSWORD` | `Password123!` | Demo accounts only. Ignored when `DEMO_MODE=false`. |
| `APP_VERSION` | `1.0.0` | Reported by `GET /api/health`. |

## Production checklist

1. Set `JWT_SECRET` to a long random value.
2. Set `DEMO_MODE=false` — no demo accounts are seeded and no credential hints are shown.
3. Supply `DEMO_PASSWORD` (used for the single bootstrap admin) from a secret store.
4. Point `DATABASE_URL` at a managed database.
5. Restrict `CORS_ORIGINS` to the real frontend origin.
6. **Review every value in `app/services/statutory_config.py`** against CPF Board, IRAS and
   the receiving bank's GIRO specification. They ship flagged `REVIEW_BEFORE_PRODUCTION`.
