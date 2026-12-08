# Clinic Ops API (`clinic-ops-api`)

RESTful API backend (`v3.2-release`) for Checklife Health Care Services. Built with FastAPI, SQLAlchemy, and Pydantic. Features JWT Bearer authentication, Admin/Staff/Clinician RBAC enforcement, PostgreSQL native ENUM alignment, persisted compliance audit trails, live DB-backed forecasting, and complete CRUD/write-back endpoints.

## Running Locally via Docker

1. Ensure Docker Desktop is running.
2. Build and start the container:
   ```bash
   docker compose up -d --build
   ```
3. Access interactive OpenAPI documentation at `http://localhost:8000/docs`.

## Environment Variables
- `DATABASE_URL`: PostgreSQL connection string (automatically falls back to `meditrack_local.db` SQLite if offline in local dev)
- `SECRET_KEY`: JWT signing secret
- `ACCESS_TOKEN_EXPIRE_MINUTES`: Token TTL in minutes (default `60`)
- `APP_VERSION`: API version tag (default `v3.2-release`)
