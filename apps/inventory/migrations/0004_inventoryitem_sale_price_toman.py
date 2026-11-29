from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("inventory", "0003_align_model_state")]
    operations = [migrations.AddField(model_name="inventoryitem", name="sale_price_toman", field=models.BigIntegerField(default=0))]
