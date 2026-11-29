from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("finance", "0008_payment_deposit")]
    operations = [
        migrations.AddField(model_name="financialaccount", name="is_active", field=models.BooleanField(default=True)),
        migrations.CreateModel(name="AccountDefault", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("method", models.CharField(choices=[("cash","نقد"),("card","کارت"),("transfer","انتقال")],max_length=20)),
            ("account",models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to="finance.financialaccount")),
            ("salon",models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,to="salons.salon")),
        ], options={"constraints":[models.UniqueConstraint(fields=("salon","method"),name="finance_default_method")]}),
    ]
