from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0011_bridal_deposit_plan"), ("finance", "0010_accountdefault_field_alignment")]

    operations = [
        migrations.AddField(model_name="payment", name="bridal_case", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="receipts", to="dashboard.bridalcase")),
    ]
