from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("staff", "0005_specialisttask_details")]
    operations = [
        migrations.AddField(model_name="specialistrequest", name="start_time", field=models.TimeField(null=True, blank=True)),
        migrations.AddField(model_name="specialistrequest", name="end_time", field=models.TimeField(null=True, blank=True)),
    ]
