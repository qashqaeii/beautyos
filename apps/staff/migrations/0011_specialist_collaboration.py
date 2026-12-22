from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("staff", "0010_stafftimeoff_hours"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="SpecialistLocation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("name", models.CharField(max_length=120)),
                ("kind", models.CharField(max_length=12, choices=[("fixed", "ثابت"), ("periodic", "دوره‌ای"), ("occasional", "موردی"), ("mobile", "سیار")])),
                ("address", models.TextField(blank=True)),
                ("travel_minutes", models.PositiveSmallIntegerField(default=0)),
                ("is_active", models.BooleanField(default=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="specialist_locations", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["name", "pk"], "indexes": [models.Index(fields=["user", "is_active"], name="staff_location_owner_idx")]},
        ),
        migrations.CreateModel(
            name="SpecialistGuestLink",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("specialist_accepted_at", models.DateTimeField(null=True, blank=True)),
                ("salon_accepted_at", models.DateTimeField(null=True, blank=True)),
                ("revoked_at", models.DateTimeField(null=True, blank=True)),
                ("guest", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="specialist_link", to="staff.guestprovider")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="specialist_guest_links", to=settings.AUTH_USER_MODEL)),
            ],
        ),
    ]
