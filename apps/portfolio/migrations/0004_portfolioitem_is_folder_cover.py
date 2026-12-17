from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("portfolio", "0003_unpublish_missing_images")]

    operations = [
        migrations.AddField(
            model_name="portfolioitem",
            name="is_folder_cover",
            field=models.BooleanField(default=False, verbose_name="کاور پوشه خدمت"),
        ),
    ]
