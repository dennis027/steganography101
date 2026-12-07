SHELL := /bin/bash
COMPOSE := docker compose
ENGINE_PY := .venv/bin/python
export UID := $(shell id -u)
export GID := $(shell id -g)

.PHONY: help env up down logs build migrate superuser test test-engine test-backend lint typecheck demo-data demo e2e

help: ## Show targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-16s %s\n",$$1,$$2}'

env: ## Create .env with random secrets (if missing)
	@test -f .env || python3 scripts/make_env.py > .env && echo ".env ready"

build: env ## Build images
	$(COMPOSE) build

up: env ## Start the dev stack (http://localhost:8080)
	$(COMPOSE) up -d --build

down: ## Stop the stack
	$(COMPOSE) down

logs: ## Tail logs
	$(COMPOSE) logs -f --tail=100

migrate: ## Apply migrations
	$(COMPOSE) exec api python manage.py migrate

superuser: ## Create an admin user interactively
	$(COMPOSE) exec api python manage.py createsuperuser

test-engine: ## Engine tests (host venv)
	cd engine && ../$(ENGINE_PY) -m pytest -q

test-backend: ## Backend tests (in container, against Postgres)
	$(COMPOSE) run --rm -e DJANGO_SETTINGS_MODULE=config.settings.test api pytest -q

test: test-engine test-backend ## All tests

lint: ## Ruff on engine and backend
	.venv/bin/ruff check engine backend

typecheck: ## mypy --strict on the engine; mypy (django-stubs) on the backend
	cd engine && ../.venv/bin/mypy src
	$(COMPOSE) run --rm --no-deps api sh -c "mypy apps config --cache-dir /tmp/mypy"

demo-data: ## Seed demo users, covers and cases
	$(COMPOSE) exec api python manage.py seed_demo

e2e: ## Playwright end-to-end tests against the running stack
	$(COMPOSE) --profile e2e run --rm e2e
