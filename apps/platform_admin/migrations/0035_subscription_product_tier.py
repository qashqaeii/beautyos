from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0034_alter_savedaudience_created_at")]
    operations = [
        migrations.AddField(
            model_name="subscriptionplan", name="product_tier",
            field=models.CharField(max_length=10, choices=[("salon", "سالن"), ("solo", "متخصص مستقل")], default="salon"),
        ),
    ]
