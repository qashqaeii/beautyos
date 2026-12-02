from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0009_platform_expense"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="PlatformRefund", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("amount_toman", models.PositiveBigIntegerField()),
            ("refunded_on", models.DateField(db_index=True)),
            ("reference", models.CharField(max_length=120, unique=True)),
            ("reason", models.CharField(max_length=300)),
            ("order", models.ForeignKey(to="platform_admin.platformsubscriptionorder", on_delete=django.db.models.deletion.PROTECT, related_name="refunds")),
            ("recorded_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, on_delete=django.db.models.deletion.SET_NULL)),
        ], options={"ordering": ["-refunded_on", "-pk"]}),
        migrations.AddConstraint(model_name="platformrefund", constraint=models.CheckConstraint(condition=models.Q(amount_toman__gt=0), name="plat_refund_positive")),
    ]
