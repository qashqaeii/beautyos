from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0009_bridal_consultation_followup")]

    operations = [
        migrations.AddField(model_name="bridalcase", name="contract_reference", field=models.CharField(blank=True, default="", max_length=80)),
        migrations.AddField(model_name="bridalcase", name="contract_signed_on", field=models.DateField(blank=True, null=True)),
    ]
