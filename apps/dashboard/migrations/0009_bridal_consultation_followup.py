from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0008_bridal_package_tier")]

    operations = [
        migrations.AddField(model_name="bridalcase", name="consultation_date", field=models.DateField(blank=True, null=True)),
        migrations.AddField(model_name="bridalcase", name="follow_up_on", field=models.DateField(blank=True, null=True)),
    ]
