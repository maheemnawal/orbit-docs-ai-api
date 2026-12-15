# Orbit Docs AI API

Production-style AI backend built with FastAPI. Users upload documents, ask questions answered from those
documents, and generate reports as background jobs. Built for PSEB AI Engineering Bootcamp, Module 8.

## Features
- Layered architecture: routers -> services -> repo -> database; versioned API under `/v1`
- SQLModel + SQLite persistence
- Authentication: `X-API-Key` header or JWT (`POST /v1/auth/token`)
- Authorization: reader / editor / admin roles
- Sliding-window rate limiting (HTTP 429)
- Document-grounded answers with provider timeout, retries and safe error handling (502 / 504)
- Secure uploads: extension allow-list, size limit, random stored filename
- Background report jobs with `Idempotency-Key` support and job status polling
- Standard error format with request IDs (`X-Request-ID`)
- `/health` and `/ready` endpoints

## Setup
```bash
python -m venv venv
venv\Scripts\activate          # Linux/Mac: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env         # Linux/Mac: cp .env.example .env
uvicorn aiapi.main:app --reload
```
Open Swagger UI at http://127.0.0.1:8000/docs

## Environment variables (`.env.example`)
| Variable | Meaning |
|---|---|
| `LLM_PROVIDER` | `local` (offline mock model) or `azure` |
| `JWT_SECRET` | Secret used to sign JWTs (use a long random value) |
| `RATE_LIMIT_PER_MINUTE` | Requests allowed per caller per minute |
| `AZURE_OPENAI_*` | Only needed when `LLM_PROVIDER=azure` |

## Demo API keys (local development only)
reader: `demo-key-123`, editor: `demo-key-456`, admin: `demo-key-789`. Send as `X-API-Key`.

## Endpoints
| Method | Endpoint | Role | Purpose |
|---|---|---|---|
| GET | /health | public | Health check |
| GET | /ready | public | Readiness check (database) |
| POST | /v1/auth/token | any key | Generate JWT |
| POST | /v1/questions | editor | Ask a question |
| GET | /v1/questions | reader | Question history |
| GET | /v1/questions/{id} | reader | One question |
| DELETE | /v1/questions/{id} | editor/admin | Delete a question |
| POST | /v1/documents | editor | Upload a document |
| GET | /v1/documents | reader | List documents |
| POST | /v1/reports | editor | Start report job (`Idempotency-Key` header) |
| GET | /v1/jobs/{id} | reader | Job status |
| POST | /v1/admin/cleanup | admin | Delete finished jobs |
| POST | /v1/ask/stream | reader | Stream an answer |

(Check the exact role of each route in `aiapi/routers/*.py` and fix this table if it differs.)

## Tests
```bash
python -m pytest -q
```
38 tests: 30 provided (unchanged) + 8 of my own in `tests/test_mine.py`. They run offline using an in-memory
database, a mock provider and FastAPI dependency overrides.

## Docker
```bash
docker build -t aiapi .
docker run -p 8000:8000 --env-file .env aiapi
```
Smoke test against a running server: `python smoke_test.py`

## Architecture note
Routers handle HTTP only. `services.py` holds business logic (retries, upload validation, idempotency),
`repo.py` holds all database queries, `providers.py` hides the AI provider behind an interface so tests can
swap in fakes. Errors are raised as `AppError` and converted to one JSON shape:
`{"error": {"code", "message", "request_id"}}`. Provider failures never expose internal details.