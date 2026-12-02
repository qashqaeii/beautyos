from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0010_platform_refund"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="PlatformMonthlyBudget", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("jalali_year", models.PositiveSmallIntegerField()),
            ("jalali_month", models.PositiveSmallIntegerField()),
            ("receipts_target", models.PositiveBigIntegerField()),
            ("expense_limit", models.PositiveBigIntegerField()),
            ("marketing_limit", models.PositiveBigIntegerField()),
            ("note", models.CharField(max_length=300, blank=True)),
            ("updated_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, on_delete=django.db.models.deletion.SET_NULL)),
        ], options={"ordering": ["-jalali_year", "-jalali_month"]}),
        migrations.AddConstraint(model_name="platformmonthlybudget", constraint=models.UniqueConstraint(fields=["jalali_year", "jalali_month"], name="plat_budget_unique_month")),
        migrations.AddConstraint(model_name="platformmonthlybudget", constraint=models.CheckConstraint(condition=models.Q(jalali_month__gte=1, jalali_month__lte=12, jalali_year__gte=1200, jalali_year__lte=1600), name="plat_budget_valid_month")),
        migrations.AddConstraint(model_name="platformmonthlybudget", constraint=models.CheckConstraint(condition=models.Q(marketing_limit__lte=models.F("expense_limit")), name="plat_budget_marketing_limit")),
    ]
