from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0003_receptiontask_details")]
    operations = [
        migrations.AddField(
            model_name="receptionhandover",
            name="handover_time",
            field=models.TimeField(blank=True, null=True),
        ),
    ]
