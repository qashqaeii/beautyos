from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0018_referral_program"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="GrowthExperiment", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("name", models.CharField(max_length=160)),
            ("hypothesis", models.TextField(max_length=1500)),
            ("metric", models.CharField(max_length=160)),
            ("control_label", models.CharField(max_length=120)),
            ("variant_label", models.CharField(max_length=120)),
            ("starts_on", models.DateField()),
            ("ends_on", models.DateField()),
            ("min_per_arm", models.PositiveIntegerField(default=100)),
            ("status", models.CharField(max_length=12, choices=[("draft", "پیش‌نویس"), ("running", "در حال اجرا"), ("closed", "پایان‌یافته")], default="draft")),
            ("control_n", models.PositiveIntegerField(default=0)),
            ("control_success", models.PositiveIntegerField(default=0)),
            ("variant_n", models.PositiveIntegerField(default=0)),
            ("variant_success", models.PositiveIntegerField(default=0)),
            ("evidence", models.TextField(max_length=2000, blank=True)),
            ("updated_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, on_delete=django.db.models.deletion.SET_NULL)),
        ], options={"ordering": ["-created_at", "-pk"]}),
        migrations.AddConstraint(model_name="growthexperiment", constraint=models.CheckConstraint(condition=models.Q(ends_on__gte=models.F("starts_on"), min_per_arm__gte=1), name="growth_exp_dates_sample")),
        migrations.AddConstraint(model_name="growthexperiment", constraint=models.CheckConstraint(condition=models.Q(control_success__lte=models.F("control_n"), variant_success__lte=models.F("variant_n")), name="growth_exp_valid_counts")),
    ]
