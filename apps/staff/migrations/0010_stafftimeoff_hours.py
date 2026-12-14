from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("staff", "0009_guest_finance")]
    operations = [
        migrations.AddField(model_name="stafftimeoff", name="start_time", field=models.TimeField(null=True, blank=True)),
        migrations.AddField(model_name="stafftimeoff", name="end_time", field=models.TimeField(null=True, blank=True)),
        migrations.AddConstraint(model_name="stafftimeoff", constraint=models.CheckConstraint(condition=(models.Q(start_time__isnull=True, end_time__isnull=True) | models.Q(start_time__isnull=False, end_time__isnull=False, start_date=models.F("end_date"), end_time__gt=models.F("start_time"))), name="staff_timeoff_valid_hours")),
    ]
