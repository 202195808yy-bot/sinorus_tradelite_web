#!/bin/sh
set -e

echo "Applying database migrations..."
python manage.py migrate --noinput

if python manage.py shell -c "from django.contrib.auth import get_user_model; from catalog.models import Product; from procurement.models import Request; import sys; sys.exit(0 if (get_user_model().objects.filter(username='finance_zhou').exists() and Product.objects.count() >= 22 and Request.objects.filter(number='RFQ-2026-0504').exists() and not Product.objects.filter(ref_price__isnull=True).exists()) else 1)"; then
  echo "Database already has users and enriched multi-supplier catalog; skipping seed_demo_data."
else
  echo "Seeding demo users, industry suppliers, and enriched multi-supplier catalog..."
  python manage.py seed_demo_data
fi

exec "$@"
