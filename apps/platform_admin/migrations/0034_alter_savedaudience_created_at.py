from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0033_seo_search_query")]
    operations = [
        migrations.AlterField(
            model_name="savedaudience",
            name="created_at",
            field=models.DateTimeField(auto_now_add=True, db_index=True),
        ),
    ]
