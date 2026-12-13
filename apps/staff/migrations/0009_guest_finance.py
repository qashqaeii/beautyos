from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("staff", "0008_provider_identity")]
    operations = [
        migrations.CreateModel(name="GuestVisitObligation", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("salon", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="%(app_label)s_%(class)s_set", to="salons.salon")),
            ("visit", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="obligation", to="staff.guestvisit")),
            ("kind", models.CharField(max_length=10, choices=[("fixed", "دستمزد حضور"), ("rent", "اجاره جایگاه")])),
            ("amount_toman", models.PositiveBigIntegerField()),
        ], options={"constraints": [models.CheckConstraint(condition=models.Q(amount_toman__gt=0), name="guest_obligation_positive")]}),
        migrations.CreateModel(name="GuestVisitPayment", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("salon", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="%(app_label)s_%(class)s_set", to="salons.salon")),
            ("obligation", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payments", to="staff.guestvisitobligation")),
            ("amount_toman", models.PositiveBigIntegerField()),
            ("request_key", models.UUIDField()),
            ("note", models.CharField(max_length=255, blank=True)),
        ], options={"constraints": [models.UniqueConstraint(fields=["salon", "request_key"], name="guest_payment_request_unique"), models.CheckConstraint(condition=models.Q(amount_toman__gt=0), name="guest_payment_positive")]}),
    ]
