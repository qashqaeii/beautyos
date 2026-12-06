from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0031_saved_audience")]
    operations = [migrations.CreateModel(
        name="TechnicalSEOScan",
        fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("origin", models.URLField(max_length=500)),
            ("results", models.JSONField(default=list)),
            ("coverage", models.PositiveIntegerField(default=0)),
        ],
        options={"ordering": ["-created_at", "-pk"]},
    )]
