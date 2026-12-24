#!/usr/bin/env bash
# Runs on Render at every deployment
set -o errexit
pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate
python manage.py seed_catalog
python manage.py ensure_admin
