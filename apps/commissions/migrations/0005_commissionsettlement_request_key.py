from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("commissions", "0004_align_model_state")]
    operations = [
        migrations.AddField(
            model_name="commissionsettlement", name="request_key",
            field=models.UUIDField(blank=True, editable=False, null=True),
        ),
        migrations.AddConstraint(
            model_name="commissionsettlement",
            constraint=models.UniqueConstraint(fields=("salon", "request_key"), name="commission_settlement_request_unique"),
        ),
    ]
