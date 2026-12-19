#!/bin/sh
set -e

echo "Applying database migrations..."
python manage.py migrate --noinput

if python manage.py shell -c "from django.contrib.auth import get_user_model; from catalog.models import Product; import sys; sys.exit(0 if (get_user_model().objects.exists() and Product.objects.count() >= 10) else 1)"; then
  echo "Database already has users and full catalog; skipping seed_demo_data."
else
  echo "Seeding demo users and multi-category product catalog..."
  python manage.py seed_demo_data
fi

exec "$@"
