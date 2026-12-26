from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0007_bridal_workspace")]

    operations = [
        migrations.AddField(
            model_name="bridalpackage",
            name="tier",
            field=models.CharField(choices=[("economy", "اقتصادی"), ("standard", "ساده"), ("vip", "VIP")], default="standard", max_length=12),
        ),
    ]
