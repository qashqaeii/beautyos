from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("staff", "0013_specialist_personal_directory"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(
            name="SpecialistPersonalAppointment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("start_at", models.DateTimeField()),
                ("end_at", models.DateTimeField()),
                ("price_toman", models.PositiveBigIntegerField()),
                ("is_cancelled", models.BooleanField(default=False)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="personal_appointments", to=settings.AUTH_USER_MODEL)),
                ("customer", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="staff.specialistcustomer")),
                ("service", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="staff.specialistservice")),
                ("location", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="staff.specialistlocation")),
                ("busy_time", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to="staff.specialistbusytime")),
            ],
            options={"ordering": ["start_at", "pk"], "constraints": [models.CheckConstraint(condition=models.Q(end_at__gt=models.F("start_at")), name="staff_personal_appt_order")]},
        ),
    ]
