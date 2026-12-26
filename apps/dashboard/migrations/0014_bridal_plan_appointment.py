from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [("dashboard", "0013_bridal_service_plan"), ("appointments", "0001_initial")]
    operations = [migrations.AddField(model_name="bridalserviceplan", name="appointment", field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="bridal_service_plan", to="appointments.appointment"))]
