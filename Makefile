.PHONY: lint test coverage build up down clean dashboard vision logs

# Run Flake8 linter across repository
lint:
	@if [ -f .venv/bin/flake8 ]; then .venv/bin/flake8 .; else flake8 .; fi

# Run the automated pytest suite (prefers .venv if available)
test:
	@if [ -f .venv/bin/pytest ]; then .venv/bin/pytest -v; else pytest -v; fi

# Run pytest with code coverage report
coverage:
	@if [ -f .venv/bin/pytest ]; then .venv/bin/pytest -v --cov=clinic-ops-api --cov=health-bi-dashboard --cov=vision-patient-counter-poc --cov-report=term-missing; else pytest -v --cov=clinic-ops-api --cov=health-bi-dashboard --cov=vision-patient-counter-poc --cov-report=term-missing; fi

# Build Docker Compose images without starting containers
build:
	cd meditrack-platform && (docker compose build 2>/dev/null || docker-compose build)

# Launch the full Dockerized stack (DB + API + Streamlit BI)
up:
	cd meditrack-platform && (docker compose up -d --build 2>/dev/null || docker-compose up -d --build)

# Stop all running containers
down:
	cd meditrack-platform && (docker compose down 2>/dev/null || docker-compose down)

# Remove Python caches, pytest artifacts, and coverage files
clean:
	find . -path './.venv' -prune -o -type d -name "__pycache__" -exec rm -rf {} +
	find . -path './.venv' -prune -o -type d -name ".pytest_cache" -exec rm -rf {} +
	rm -rf .coverage htmlcov .mypy_cache
	find . -path './.venv' -prune -o -type f -name "*.pyc" -delete

# Launch the Streamlit BI Portal locally
dashboard:
	@if [ -f .venv/bin/streamlit ]; then cd health-bi-dashboard && ../.venv/bin/streamlit run app.py; else cd health-bi-dashboard && streamlit run app.py; fi

# Launch the YOLOv8 Computer Vision pipeline locally
vision:
	@if [ -f .venv/bin/python3 ]; then cd vision-patient-counter-poc && ../.venv/bin/python3 main.py; else cd vision-patient-counter-poc && python3 main.py; fi

# Stream live container logs
logs:
	cd meditrack-platform && (docker compose logs -f 2>/dev/null || docker-compose logs -f)
