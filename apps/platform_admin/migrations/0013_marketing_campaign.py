from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0012_platform_expense_schedule"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="MarketingCampaign", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("name", models.CharField(max_length=180)),
            ("code", models.SlugField(max_length=80, unique=True)),
            ("channel", models.CharField(max_length=80)),
            ("objective", models.TextField(max_length=1000)),
            ("starts_on", models.DateField()),
            ("ends_on", models.DateField()),
            ("budget_toman", models.PositiveBigIntegerField(default=0)),
            ("target_leads", models.PositiveIntegerField(default=0)),
            ("status", models.CharField(max_length=20, choices=[("draft", "پیش‌نویس"), ("active", "در حال اجرا"), ("paused", "متوقف"), ("completed", "تکمیل‌شده")], default="draft", db_index=True)),
            ("updated_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, on_delete=django.db.models.deletion.SET_NULL)),
        ], options={"ordering": ["-starts_on", "-pk"]}),
        migrations.AddConstraint(model_name="marketingcampaign", constraint=models.CheckConstraint(condition=models.Q(ends_on__gte=models.F("starts_on")), name="plat_campaign_dates")),
    ]
