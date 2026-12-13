from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0035_subscription_product_tier")]
    operations = [
        migrations.CreateModel(
            name="SubscriptionUpgradeDraft",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("request_key", models.UUIDField(unique=True)),
                ("source_updated_at", models.DateTimeField()),
                ("source_ends_at", models.DateTimeField()),
                ("target_period_days", models.PositiveSmallIntegerField()),
                ("list_price_toman", models.PositiveBigIntegerField()),
                ("credit_toman", models.PositiveBigIntegerField()),
                ("applied_credit_toman", models.PositiveBigIntegerField()),
                ("payable_toman", models.PositiveBigIntegerField()),
                ("expires_at", models.DateTimeField()),
                ("canceled_at", models.DateTimeField(blank=True, null=True)),
                ("subscription", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="upgrade_drafts", to="platform_admin.salonsubscription")),
                ("source_plan", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="platform_admin.subscriptionplan")),
                ("target_plan", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="platform_admin.subscriptionplan")),
            ],
            options={"constraints": [
                models.CheckConstraint(condition=~models.Q(source_plan=models.F("target_plan")), name="upgrade_different_plans"),
                models.CheckConstraint(condition=models.Q(target_period_days__gt=0, list_price_toman__gt=0), name="upgrade_positive_period_price"),
                models.CheckConstraint(condition=models.Q(credit_toman__gte=models.F("applied_credit_toman")), name="upgrade_credit_cap"),
                models.CheckConstraint(condition=models.Q(list_price_toman=models.F("applied_credit_toman")+models.F("payable_toman")), name="upgrade_price_balance"),
            ]},
        ),
    ]
