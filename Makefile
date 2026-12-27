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
	printf "SELECT 'CREATE DATABASE tandyropt_test OWNER tandyropt' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'tandyropt_test')\\\\gexec\n" | docker compose exec -T tandyr-postgres psql -U tandyropt -d postgres
	docker compose exec -T -e DATABASE_SYNC_URL=postgresql+psycopg://tandyropt:change_me_local_dev_only@tandyr-postgres:5432/tandyropt_test tandyr-backend alembic upgrade head
	docker compose exec -T -e ENVIRONMENT=test -e COVERAGE_FILE=/tmp/.coverage -e DATABASE_URL=postgresql+asyncpg://tandyropt:change_me_local_dev_only@tandyr-postgres:5432/tandyropt_test -e DATABASE_SYNC_URL=postgresql+psycopg://tandyropt:change_me_local_dev_only@tandyr-postgres:5432/tandyropt_test tandyr-backend pytest tests -v --cov=app --cov-report=term-missing
