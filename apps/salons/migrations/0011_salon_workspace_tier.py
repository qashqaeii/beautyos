from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("salons", "0010_salon_opening_hours")]
    operations = [
        migrations.AddField(
            model_name="salon", name="workspace_tier",
            field=models.CharField(max_length=10, choices=[("salon", "سالن زیبایی تیمی"), ("solo", "سالن زیبایی شخصی")], default="salon"),
        ),
    ]
