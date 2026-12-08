from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("staff", "0003_specialisttask"), ("salons", "0010_salon_opening_hours")]
    operations = [
        migrations.CreateModel(
            name="SpecialistRequest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("kind", models.CharField(max_length=20, choices=[("leave", "مرخصی"), ("shift", "تغییر شیفت"), ("settlement", "تسویه پورسانت"), ("service", "افزودن تخصص"), ("material", "تأمین مواد")])),
                ("status", models.CharField(max_length=20, choices=[("pending", "در انتظار بررسی"), ("approved", "تأیید شده"), ("rejected", "رد شده"), ("withdrawn", "پس گرفته شده")], default="pending")),
                ("description", models.TextField(max_length=1000)),
                ("start_date", models.DateField(blank=True, null=True)),
                ("end_date", models.DateField(blank=True, null=True)),
                ("review_note", models.CharField(max_length=500, blank=True)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("salon", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="%(app_label)s_%(class)s_set", to="salons.salon")),
                ("staff", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="specialist_requests", to="staff.staffprofile")),
                ("reviewer", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="reviewed_specialist_requests", to="salons.salonmembership")),
            ],
            options={"ordering": ["-created_at", "-pk"], "indexes": [models.Index(fields=["salon", "status", "staff"], name="staff_request_queue_idx")]},
        ),
    ]
