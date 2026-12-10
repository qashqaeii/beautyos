from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("waitlist", "0002_align_model_state")]
    operations = [
        migrations.AddField(
            model_name="waitlistentry",
            name="preferred_time",
            field=models.TimeField(blank=True, null=True),
        ),
    ]
