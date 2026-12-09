# FastAPI Backend Template

A FastAPI port of `backend-template-ts`, with the same HTTP API so
`frontend-template-next` works against either backend.

- PostgreSQL with SQLAlchemy 2 (async) and Alembic migrations
- Roles and permissions, with seeders
- JWT authentication in HTTP-only access and refresh cookies (Bearer access
  tokens also accepted), backed by a `sessions` table with refresh-token rotation
- Password identities in `auth_identities`, plus Google SSO
- Invitations and password resets by email (MJML templates)
- Devices: registration, heartbeat, push tokens and revocation
- Avatar uploads normalized with Pillow, stored locally or on Cloudinary
- Docker Compose setup with Postgres, Mailpit and PgAdmin

## API conventions

Python code and the database use `snake_case`. The JSON API uses `camelCase`:
every schema extends `CamelModel` (`app/core/schemas.py`), which serializes
responses by alias and accepts both spellings in requests.

Errors keep the NestJS shape:

```json
{ "statusCode": 400, "message": "Invalid credentials", "error": "Bad Request" }
```

Validation errors return `400` (not FastAPI's default `422`) with a list of
messages. See [docs/API.md](docs/API.md) for every endpoint.

## Getting started

### Requirements

- [uv](https://docs.astral.sh/uv/) (installs Python 3.12 if needed)
- Docker

### Configure environment variables

```bash
cp .env.example .env
```

`PUBLIC_FE_APP_URL` is used to build invitation and password-reset links,
`CORS_ORIGINS` lists the origins allowed to send credentialed requests, and
`PUBLIC_BASE_URL` builds the URLs of locally stored avatars. In production use
a strong `JWT_SECRET`, real SMTP credentials and the `CLOUDINARY_*` settings:
production always stores avatars on Cloudinary.

### Run with Docker

```bash
docker compose up
```

The `api` container installs dependencies, applies migrations and starts
uvicorn with reload.

- API: http://localhost:8000/api
- Interactive docs: http://localhost:8000/api/docs
- Mailpit (catches outgoing mail): http://localhost:8025
- PgAdmin: http://localhost:5050
- Postgres: localhost:5432

Seed roles, permissions and the default admin, then 10 demo users:

```bash
docker compose exec api python -m app.commands.seed_permissions_roles
```

```bash
docker compose exec api python -m app.commands.seed_users
```

### Run locally

Start only the database, then the API on your machine:

```bash
docker compose up -d db
```

```bash
make install migrate seed dev
```

With `MAIL_TRANSPORT=console` emails are logged instead of sent.

## Logging in

After seeding, sign in with `DEFAULT_ADMIN_EMAIL` / `DEFAULT_ADMIN_PASSWORD`
(`admin@mail.com` / `admin` with the example settings). Demo users are
`user1@mail.com` … `user10@mail.com` with `DEMO_USER_PASSWORD`
(default `Password123!`).

## Useful commands

| Command                   | Description                                     |
| ------------------------- | ----------------------------------------------- |
| `make dev`                | Run the API locally with reload                 |
| `make migrate`            | Apply migrations                                |
| `make migration m="..."`  | Autogenerate a migration from model changes     |
| `make seed`               | Seed permissions, roles and the admin user      |
| `make seed-users`         | Seed 10 regular users                           |
| `make test`               | Run the test suite (needs Postgres, see below)  |
| `make lint` / `make format` | Check or fix style with ruff                  |

## Tests

The tests are integration tests against a real Postgres database, `test_db`,
which the compose `db` service creates on first start
(`init_testdb.sql`). They rebuild the schema with Alembic, so migrations are
tested too, and read their settings from `.env.test`.

```bash
docker compose up -d db
```

```bash
make test
```

## Project structure

```bash
app/
  core/          # settings, database, security, camelCase schemas, errors
  models/        # SQLAlchemy models
  auth/          # login, sessions, cookies, SSO, password links
  users/         # users, profile and avatar uploads
  roles/         # roles
  permissions/   # permissions
  devices/       # device registration, heartbeat, push tokens
  mail/          # mail sending and MJML templates
  storage/       # local and Cloudinary file storage
  commands/      # seeders
alembic/         # migrations
tests/           # integration tests
```

## Differences from backend-template-ts

The API contract is the same; these behaviours differ on purpose:

- Database tables and columns are `snake_case`, managed by Alembic migrations
  instead of TypeORM `synchronize`.
- Refresh tokens are stored as SHA-256 hashes. The Nest template uses bcrypt,
  which only compares the first 72 bytes, and those bytes are nearly the same
  for every refresh token of a user.
- Every authenticated request checks that its session is still active, so
  logout and revocation take effect immediately instead of when the access
  token expires.
- Invalid or missing refresh tokens return `401` (Nest returns `400`).
- Resetting a password signs the user out everywhere; changing it from the
  profile signs out every other session.
- Revoking a device also revokes its sessions.
- `GET /users` supports the `search` query parameter the frontend already sends.
- Duplicate emails return `409`; missing users, roles and devices return `404`.
- System roles cannot be renamed, and users of a deactivated role lose its
  permissions.
- Admins cannot delete their own account.
- Avatar uploads are rate limited (5 per minute per user, in memory).
- CORS allows the origins in `CORS_ORIGINS` instead of `*`.

## Next steps

- Date range, filters and sorting for paginated lists
- Rate limits and audit logs on auth endpoints
- Email verification and an email-change confirmation flow
- A shared store (e.g. Redis) for rate limiting across several instances
