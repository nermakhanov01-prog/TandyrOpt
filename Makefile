.PHONY: e2e test-frontend load-test test lint bootstrap-tenant up down build logs migrate seed seed-han-nan test-backend test-unit backup restore verify-backup-restore

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f --tail=100

migrate:
	docker compose exec tandyr-backend alembic upgrade head

seed: seed-han-nan

seed-han-nan:
	docker compose exec -T tandyr-backend python -m seeds.han_nan_seed

test: test-backend

lint:
	docker compose exec -T tandyr-backend ruff check --no-cache app tests

bootstrap-tenant:
	docker compose exec tandyr-backend python -m seeds.bootstrap_tenant --slug "$(SLUG)" --name "$(NAME)" --email "$(EMAIL)"

TEST_ENV = -e ENVIRONMENT=test -e COVERAGE_FILE=/tmp/.coverage -e DATABASE_URL=postgresql+asyncpg://tandyropt:change_me_local_dev_only@tandyr-postgres:5432/tandyropt_test -e DATABASE_SYNC_URL=postgresql+psycopg://tandyropt:change_me_local_dev_only@tandyr-postgres:5432/tandyropt_test

test-unit:
	docker compose exec -T $(TEST_ENV) tandyr-backend pytest tests/unit -v

e2e:
	bash scripts/run_e2e.sh

test-frontend:
	docker run --rm -v "$(CURDIR)/frontend:/src:ro" -w /work node:22-alpine sh -c 'tar -C /src --exclude=node_modules --exclude=.next -cf - . | tar -xf - && npm ci --no-audit --no-fund && npm run typecheck && npm run lint && npm test'

load-test:
	docker compose exec -T $(TEST_ENV) tandyr-backend python -m tests.load.run_load_test

test-backend:
	printf "SELECT 'CREATE DATABASE tandyropt_test OWNER tandyropt' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'tandyropt_test')\\\\gexec\n" | docker compose exec -T tandyr-postgres psql -U tandyropt -d postgres
	docker compose exec -T -e DATABASE_SYNC_URL=postgresql+psycopg://tandyropt:change_me_local_dev_only@tandyr-postgres:5432/tandyropt_test tandyr-backend alembic upgrade head
	docker compose exec -T -e ENVIRONMENT=test -e COVERAGE_FILE=/tmp/.coverage -e DATABASE_URL=postgresql+asyncpg://tandyropt:change_me_local_dev_only@tandyr-postgres:5432/tandyropt_test -e DATABASE_SYNC_URL=postgresql+psycopg://tandyropt:change_me_local_dev_only@tandyr-postgres:5432/tandyropt_test tandyr-backend pytest tests -v --cov=app --cov-report=term-missing

backup:
	bash scripts/backup_db.sh

restore:
	bash scripts/restore_db.sh "$(FILE)" "$(DB)"

verify-backup-restore:
	bash scripts/backup_db.sh /tmp/tandyropt_verify.dump
	docker compose exec -T tandyr-postgres psql -U tandyropt -d postgres -c "DROP DATABASE IF EXISTS tandyropt_restore_check;"
	bash scripts/restore_db.sh /tmp/tandyropt_verify.dump tandyropt_restore_check
	docker compose exec -T tandyr-postgres psql -U tandyropt -d tandyropt_restore_check -c "SELECT count(*) AS tables_count FROM information_schema.tables WHERE table_schema='public'; SELECT tgname FROM pg_trigger WHERE tgname='trg_prevent_financial_ledger_mutation'; SELECT slug FROM tenants;"
	docker compose exec -T tandyr-postgres psql -U tandyropt -d postgres -c "DROP DATABASE IF EXISTS tandyropt_restore_check;"
	rm -f /tmp/tandyropt_verify.dump
