from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0006_sales_crm"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="CustomerSuccessTask", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("kind", models.CharField(max_length=20, choices=[("onboarding", "راه‌اندازی"), ("recovery", "بازیابی فعالیت"), ("renewal", "تمدید اشتراک"), ("support", "پیگیری پشتیبانی"), ("other", "سایر")])),
            ("note", models.TextField(max_length=2000)),
            ("due_at", models.DateTimeField(db_index=True)),
            ("completed_at", models.DateTimeField(null=True, blank=True)),
            ("outcome", models.TextField(max_length=2000, blank=True)),
            ("salon", models.ForeignKey(to="salons.salon", on_delete=django.db.models.deletion.CASCADE, related_name="success_tasks")),
            ("owner", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=django.db.models.deletion.SET_NULL, related_name="success_tasks")),
            ("created_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="created_success_tasks")),
            ("completed_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=django.db.models.deletion.SET_NULL, related_name="completed_success_tasks")),
        ], options={"ordering": ["due_at", "pk"]}),
    ]
