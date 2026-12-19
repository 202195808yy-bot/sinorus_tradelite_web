from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="quality_grade",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="product",
            name="specs_cn",
            field=models.CharField(blank=True, default="", max_length=240),
        ),
        migrations.AddField(
            model_name="product",
            name="specs_ru",
            field=models.CharField(blank=True, default="", max_length=240),
        ),
        migrations.AlterField(
            model_name="product",
            name="photo_url",
            field=models.CharField(blank=True, default="", max_length=500),
        ),
    ]
