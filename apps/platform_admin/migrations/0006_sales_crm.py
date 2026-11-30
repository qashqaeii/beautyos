from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
from django.core.validators import MaxValueValidator


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0005_platform_subscription_order"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="SalesLead", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("name", models.CharField(max_length=180)),
            ("phone", models.CharField(max_length=32, blank=True, db_index=True)),
            ("source", models.CharField(max_length=120, blank=True)),
            ("stage", models.CharField(max_length=20, choices=[("new", "سرنخ جدید"), ("contacted", "تماس اولیه"), ("demo", "معرفی محصول"), ("trial", "آزمایشی"), ("won", "خرید موفق"), ("lost", "عدم خرید")], default="new", db_index=True)),
            ("score", models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(100)])),
            ("next_followup", models.DateTimeField(null=True, blank=True, db_index=True)),
            ("loss_reason", models.CharField(max_length=250, blank=True)),
            ("salon", models.ForeignKey("salons.salon", null=True, blank=True, on_delete=django.db.models.deletion.SET_NULL, related_name="sales_leads")),
            ("owner", models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=django.db.models.deletion.SET_NULL, related_name="platform_sales_leads")),
        ], options={"ordering": ["-created_at", "-pk"]}),
        migrations.CreateModel(name="SalesActivity", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("kind", models.CharField(max_length=20, choices=[("call", "تماس"), ("meeting", "جلسه"), ("note", "یادداشت")])),
            ("note", models.TextField(max_length=4000)),
            ("lead", models.ForeignKey(to="platform_admin.saleslead", on_delete=django.db.models.deletion.CASCADE, related_name="activities")),
            ("author", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, on_delete=django.db.models.deletion.SET_NULL)),
        ], options={"ordering": ["-created_at", "-pk"]}),
    ]
