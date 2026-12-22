from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("staff", "0014_specialist_personal_appointment")]
    operations = [
        migrations.CreateModel(
            name="SpecialistPersonalPayment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("amount_toman", models.PositiveBigIntegerField()),
                ("note", models.CharField(max_length=250, blank=True)),
                ("appointment", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payments", to="staff.specialistpersonalappointment")),
            ],
            options={"ordering": ["-created_at", "-pk"], "constraints": [models.CheckConstraint(condition=models.Q(amount_toman__gt=0), name="staff_personal_payment_positive")]},
        ),
    ]
