.PHONY: install dev up down migrate migration seed seed-users test lint format

install:
	uv sync

dev:
	uv run uvicorn app.main:app --reload --port 8000

up:
	docker compose up

down:
	docker compose down

migrate:
	uv run alembic upgrade head

# Usage: make migration m="add something"
migration:
	uv run alembic revision --autogenerate -m "$(m)"

seed:
	uv run python -m app.commands.seed_permissions_roles

seed-users:
	uv run python -m app.commands.seed_users

test:
	ENVIRONMENT=test uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .
