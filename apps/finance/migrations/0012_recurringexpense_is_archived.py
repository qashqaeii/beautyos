from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("finance", "0011_payment_bridal_case")]

    operations = [
        migrations.AddField(model_name="recurringexpense", name="is_archived", field=models.BooleanField(default=False)),
    ]
