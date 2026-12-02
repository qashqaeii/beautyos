from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0022_platform_communications"), ("website", "0003_contact_inquiry"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="SEOKeyword", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("phrase", models.CharField(max_length=160, unique=True)),
            ("cluster", models.CharField(max_length=100, blank=True)),
            ("intent", models.CharField(max_length=16, choices=[("info", "اطلاعاتی"), ("commercial", "بررسی خرید"), ("transaction", "خرید"), ("navigation", "ناوبری")], default="info")),
            ("priority", models.PositiveSmallIntegerField(default=3)),
            ("status", models.CharField(max_length=16, choices=[("idea", "فرصت"), ("planned", "برنامه‌ریزی‌شده"), ("covered", "پوشش داده‌شده")], default="idea")),
            ("note", models.CharField(max_length=500, blank=True)),
            ("article", models.ForeignKey(to="website.blogpost", null=True, blank=True, on_delete=deletion.SET_NULL)),
        ], options={"ordering": ["-priority", "phrase", "pk"]}),
        migrations.AddConstraint(model_name="seokeyword", constraint=models.CheckConstraint(condition=models.Q(priority__gte=1, priority__lte=5), name="plat_seo_keyword_priority")),
        migrations.CreateModel(name="EditorialPlan", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("title", models.CharField(max_length=200)),
            ("scheduled_on", models.DateField(db_index=True)),
            ("status", models.CharField(max_length=16, choices=[("idea", "ایده"), ("writing", "در حال نگارش"), ("review", "بازبینی"), ("ready", "آماده انتشار")], default="idea")),
            ("brief", models.TextField(max_length=3000, blank=True)),
            ("keyword", models.ForeignKey(to="platform_admin.seokeyword", null=True, blank=True, on_delete=deletion.SET_NULL)),
            ("article", models.OneToOneField(to="website.blogpost", null=True, blank=True, on_delete=deletion.SET_NULL)),
            ("owner", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=deletion.SET_NULL)),
        ], options={"ordering": ["scheduled_on", "pk"]}),
    ]
