from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0002_product_quality_specs"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="ref_price",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
        ),
        migrations.AddField(
            model_name="product",
            name="ref_currency",
            field=models.CharField(default="CNY", max_length=3),
        ),
        migrations.AddField(
            model_name="product",
            name="lead_days",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
    ]
