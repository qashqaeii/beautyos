from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("appointments", "0005_align_model_state")]
    operations = [
        migrations.AddField(model_name="appointment", name="service_started_at", field=models.DateTimeField(null=True, blank=True)),
        migrations.AddField(model_name="appointment", name="specialist_notes", field=models.TextField(blank=True, max_length=4000)),
    ]
