.PHONY: install migrate demo run test lint coverage check doctor docker-up docker-down

install:
	pip install -r requirements-dev.txt

migrate:
	python manage.py migrate

demo:
	python manage.py init_data
	python manage.py create_demo_account

run:
	python manage.py runserver 8014

test:
	python manage.py test

lint:
	python -m ruff check .

coverage:
	coverage run manage.py test
	coverage report

check:
	python manage.py check
	python manage.py makemigrations --check --dry-run
	python -m ruff check .

doctor:
	python manage.py obs_doctor

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down
