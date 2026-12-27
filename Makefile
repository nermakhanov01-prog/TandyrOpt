.PHONY: up down build logs migrate seed test-backend test-unit backup restore

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f --tail=100

migrate:
	docker compose exec tandyr-backend alembic upgrade head

seed:
	docker compose exec tandyr-backend python -m seeds.han_nan_seed

test-unit:
	docker compose exec tandyr-backend pytest tests/unit -v

test-backend:
	docker compose exec -e ENVIRONMENT=test -e COVERAGE_FILE=/tmp/.coverage tandyr-backend pytest tests -v --cov=app --cov-report=term-missing
