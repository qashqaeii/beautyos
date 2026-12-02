from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0007_customer_success_task"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="CustomerFeedback", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("kind", models.CharField(max_length=20, choices=[("csat", "رضایت مشتری"), ("nps", "وفاداری مشتری"), ("feature", "درخواست امکانات"), ("interview", "مصاحبه مشتری"), ("complaint", "شکایت")], db_index=True)),
            ("score", models.PositiveSmallIntegerField(null=True, blank=True)),
            ("comment", models.TextField(max_length=3000, blank=True)),
            ("source", models.CharField(max_length=120)),
            ("received_at", models.DateTimeField(db_index=True)),
            ("status", models.CharField(max_length=20, choices=[("new", "جدید"), ("review", "در حال بررسی"), ("closed", "بسته")], default="new", db_index=True)),
            ("salon", models.ForeignKey(to="salons.salon", on_delete=django.db.models.deletion.CASCADE, related_name="platform_feedback")),
            ("recorded_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, on_delete=django.db.models.deletion.SET_NULL)),
        ], options={"ordering": ["-received_at", "-pk"]}),
        migrations.AddConstraint(model_name="customerfeedback", constraint=models.CheckConstraint(condition=(
            models.Q(kind="csat", score__isnull=False, score__gte=1, score__lte=5)
            | models.Q(kind="nps", score__isnull=False, score__gte=0, score__lte=10)
            | models.Q(kind__in=["feature", "interview", "complaint"], score__isnull=True)
        ), name="plat_feedback_valid_score")),
    ]
