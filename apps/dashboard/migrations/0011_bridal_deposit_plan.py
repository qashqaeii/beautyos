from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0010_bridal_contract_metadata")]

    operations = [
        migrations.AddField(model_name="bridalcase", name="planned_deposit_toman", field=models.PositiveBigIntegerField(default=0)),
        migrations.AddField(model_name="bridalcase", name="deposit_due_on", field=models.DateField(blank=True, null=True)),
    ]
