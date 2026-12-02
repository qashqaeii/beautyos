from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0011_platform_monthly_budget"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="PlatformExpenseSchedule", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("title", models.CharField(max_length=180)),
            ("category", models.CharField(max_length=20, choices=[("hosting","زیرساخت و سرور"),("marketing","بازاریابی"),("staff","حقوق و تیم"),("software","نرم‌افزار"),("tax","مالیات و عوارض"),("other","سایر")])),
            ("expected_toman", models.PositiveBigIntegerField()),
            ("interval_months", models.PositiveSmallIntegerField(default=1)),
            ("anchor_day", models.PositiveSmallIntegerField()),
            ("next_due", models.DateField(db_index=True)),
            ("is_active", models.BooleanField(default=True)),
            ("created_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, on_delete=django.db.models.deletion.SET_NULL)),
        ], options={"ordering": ["next_due", "pk"]}),
        migrations.AddConstraint(model_name="platformexpenseschedule", constraint=models.CheckConstraint(condition=models.Q(expected_toman__gt=0), name="plat_schedule_positive")),
        migrations.AddConstraint(model_name="platformexpenseschedule", constraint=models.CheckConstraint(condition=models.Q(interval_months__gte=1, interval_months__lte=12, anchor_day__gte=1, anchor_day__lte=31), name="plat_schedule_interval")),
        migrations.CreateModel(name="PlatformScheduledPayment", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("due_on", models.DateField()),
            ("schedule", models.ForeignKey(to="platform_admin.platformexpenseschedule", on_delete=django.db.models.deletion.PROTECT, related_name="payments")),
            ("expense", models.OneToOneField(to="platform_admin.platformexpense", on_delete=django.db.models.deletion.PROTECT, related_name="scheduled_payment")),
        ]),
        migrations.AddConstraint(model_name="platformscheduledpayment", constraint=models.UniqueConstraint(fields=["schedule", "due_on"], name="plat_schedule_unique_due")),
    ]
