from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0004_receptionhandover_time")]
    operations = [migrations.AddField(model_name="receptionlead", name="follow_up_time", field=models.TimeField(blank=True, null=True))]
