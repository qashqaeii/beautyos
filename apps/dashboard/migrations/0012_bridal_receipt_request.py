from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0011_bridal_deposit_plan"), ("finance", "0011_payment_bridal_case")]

    operations = [
        migrations.CreateModel(name="BridalReceiptRequest", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("request_key", models.UUIDField()),
            ("case", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="receipt_requests", to="dashboard.bridalcase")),
            ("payment", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="bridal_receipt_request", to="finance.payment")),
            ("salon", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="%(app_label)s_%(class)s_set", to="salons.salon")),
        ]),
        migrations.AddConstraint(model_name="bridalreceiptrequest", constraint=models.UniqueConstraint(fields=("salon", "request_key"), name="dash_bridal_receipt_request_key")),
    ]
