#!/bin/sh
set -e

echo "Applying database migrations..."
python manage.py migrate --noinput

if python manage.py shell -c "from django.contrib.auth import get_user_model; import sys; sys.exit(0 if get_user_model().objects.exists() else 1)"; then
  echo "Database already has users; skipping seed_demo_data."
else
  echo "Empty database detected; running seed_demo_data..."
  python manage.py seed_demo_data
fi

exec "$@"
