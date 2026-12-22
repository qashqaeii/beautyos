from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("staff", "0012_specialist_busy_time"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="SpecialistCustomer",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("full_name", models.CharField(max_length=150)),
                ("phone", models.CharField(max_length=20, blank=True)),
                ("notes", models.TextField(blank=True)),
                ("is_active", models.BooleanField(default=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="personal_customers", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["full_name", "pk"], "indexes": [models.Index(fields=["user", "is_active"], name="staff_pcustomer_owner_idx")]},
        ),
        migrations.CreateModel(
            name="SpecialistService",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("name", models.CharField(max_length=120)),
                ("duration_minutes", models.PositiveSmallIntegerField()),
                ("price_toman", models.PositiveBigIntegerField(default=0)),
                ("is_active", models.BooleanField(default=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="personal_services", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["name", "pk"], "constraints": [models.CheckConstraint(condition=models.Q(duration_minutes__gt=0), name="staff_pservice_duration")]},
        ),
    ]
