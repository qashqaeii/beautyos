from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0032_technical_seo_scan")]
    operations = [migrations.CreateModel(name="SEOSearchQuery", fields=[
        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
        ("property_key", models.CharField(max_length=200)),
        ("day", models.DateField()),
        ("phrase", models.CharField(max_length=500)),
        ("clicks", models.PositiveBigIntegerField()),
        ("impressions", models.PositiveBigIntegerField()),
        ("position", models.DecimalField(max_digits=10, decimal_places=3, null=True)),
    ], options={"constraints":[models.UniqueConstraint(fields=["property_key","day","phrase"], name="plat_seo_query_unique")]})]
