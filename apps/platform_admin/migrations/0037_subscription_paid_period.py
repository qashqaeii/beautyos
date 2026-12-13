from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0036_subscription_upgrade_draft")]
    operations = [
        migrations.CreateModel(
            name="SubscriptionPaidPeriod",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("starts_at", models.DateTimeField()),
                ("ends_at", models.DateTimeField()),
                ("paid_toman", models.PositiveBigIntegerField()),
                ("subscription", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="paid_periods", to="platform_admin.salonsubscription")),
                ("order", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="paid_period", to="platform_admin.platformsubscriptionorder")),
            ],
            options={
                "constraints": [models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="paid_period_positive_duration")],
                "indexes": [models.Index(fields=["subscription", "starts_at"], name="paid_period_sub_start_idx")],
            },
        ),
    ]
