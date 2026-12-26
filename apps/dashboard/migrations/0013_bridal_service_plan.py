from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [("dashboard", "0012_bridal_receipt_request"), ("staff", "0001_initial"), ("services", "0001_initial")]
    operations = [migrations.CreateModel(name="BridalServicePlan", fields=[
        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
        ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
        ("updated_at", models.DateTimeField(auto_now=True)),
        ("start_at", models.DateTimeField()),
        ("end_at", models.DateTimeField()),
        ("notes", models.CharField(max_length=500, blank=True)),
        ("case", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="service_plans", to="dashboard.bridalcase")),
        ("service", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="services.service")),
        ("staff", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="staff.staffprofile")),
        ("salon", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="%(app_label)s_%(class)s_set", to="salons.salon")),
    ], options={"ordering":["start_at","pk"],"indexes":[models.Index(fields=["salon","staff","start_at"], name="bridal_staff_slot_idx")]}),]
