from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0008_customer_feedback"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="PlatformExpense", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("category", models.CharField(max_length=20, choices=[["hosting","زیرساخت و سرور"],["marketing","بازاریابی"],["staff","حقوق و تیم"],["software","نرم‌افزار"],["tax","مالیات و عوارض"],["other","سایر"]], db_index=True)),
            ("title", models.CharField(max_length=180)),
            ("amount_toman", models.PositiveBigIntegerField()),
            ("paid_on", models.DateField(db_index=True)),
            ("recurring", models.BooleanField(default=False)),
            ("reference", models.CharField(max_length=120, blank=True)),
            ("note", models.TextField(max_length=2000, blank=True)),
            ("recorded_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="recorded_platform_expenses")),
            ("voided_at", models.DateTimeField(null=True, blank=True)),
            ("voided_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=django.db.models.deletion.SET_NULL, related_name="voided_platform_expenses")),
            ("void_reason", models.CharField(max_length=300, blank=True)),
        ], options={"ordering": ["-paid_on", "-pk"]}),
        migrations.AddConstraint(model_name="platformexpense", constraint=models.CheckConstraint(condition=models.Q(amount_toman__gt=0), name="plat_expense_positive")),
    ]
