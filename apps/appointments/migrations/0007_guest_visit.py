from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("appointments", "0006_specialist_service_details"), ("staff", "0008_provider_identity")]
    operations = [
        migrations.AddField(model_name="appointment", name="guest_visit",
            field=models.ForeignKey(to="staff.guestvisit", on_delete=django.db.models.deletion.PROTECT,
                null=True, blank=True, related_name="appointments")),
    ]
