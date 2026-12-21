from datetime import timedelta

from django.db import migrations


def backfill_settled_stage(apps, schema_editor):
    Order = apps.get_model("orders", "Order")
    OrderStage = apps.get_model("orders", "OrderStage")

    for order in Order.objects.all():
        if OrderStage.objects.filter(order=order, stage_code="SETTLED").exists():
            continue
        last_stage = (
            OrderStage.objects.filter(order=order)
            .order_by("-planned_date", "-id")
            .first()
        )
        if last_stage and last_stage.planned_date:
            planned = last_stage.planned_date + timedelta(days=3)
        else:
            planned = order.created_at.date() + timedelta(days=21)

        is_done = order.status == "completed"
        actual = None
        actor = None
        if is_done:
            actual = (last_stage.actual_date if last_stage and last_stage.actual_date else order.updated_at.date())
            actor = last_stage.actor if last_stage else order.buyer

        OrderStage.objects.create(
            order=order,
            stage_code="SETTLED",
            planned_date=planned,
            actual_date=actual,
            status="completed" if is_done else "pending",
            actor=actor,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("orders", "0002_initial"),
    ]

    operations = [
        migrations.RunPython(backfill_settled_stage, migrations.RunPython.noop),
    ]
