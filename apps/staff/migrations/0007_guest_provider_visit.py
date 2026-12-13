from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("staff", "0006_specialistrequest_times")]
    operations = [
        migrations.CreateModel(
            name="GuestProvider",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("name", models.CharField(max_length=120)),
                ("phone", models.CharField(blank=True, max_length=16)),
                ("specialty", models.CharField(blank=True, max_length=80)),
                ("is_active", models.BooleanField(default=True)),
                ("salon", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="%(app_label)s_%(class)s_set", to="salons.salon")),
                ("services", models.ManyToManyField(blank=True, related_name="guest_providers", to="services.service")),
            ],
            options={"ordering": ["name", "pk"], "indexes": [models.Index(fields=["salon", "is_active"], name="staff_guest_active_idx")]},
        ),
        migrations.CreateModel(
            name="GuestVisit",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("day", models.DateField()),
                ("start_time", models.TimeField()),
                ("end_time", models.TimeField()),
                ("mode", models.CharField(choices=[("percent", "درصدی"), ("fixed", "مبلغ ثابت همکاری"), ("rent", "اجاره جایگاه")], max_length=10)),
                ("amount", models.PositiveBigIntegerField(help_text="درصد صحیح یا مبلغ به تومان")),
                ("cancelled", models.BooleanField(default=False)),
                ("salon", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="%(app_label)s_%(class)s_set", to="salons.salon")),
                ("guest", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="visits", to="staff.guestprovider")),
            ],
            options={"ordering": ["-day", "start_time", "pk"], "indexes": [models.Index(fields=["salon", "day"], name="staff_guest_visit_day_idx")], "constraints": [
                models.CheckConstraint(condition=models.Q(end_time__gt=models.F("start_time")), name="staff_guest_visit_time_order"),
                models.CheckConstraint(condition=~models.Q(mode="percent") | models.Q(amount__lte=100), name="staff_guest_visit_percent_limit"),
            ]},
        ),
    ]
