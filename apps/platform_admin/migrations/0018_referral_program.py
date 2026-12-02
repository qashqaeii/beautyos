from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0017_subscription_coupon"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="ReferralCode", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("code", models.SlugField(max_length=40, unique=True)),
            ("reward_toman", models.PositiveBigIntegerField(default=0)),
            ("is_active", models.BooleanField(default=True)),
            ("salon", models.OneToOneField(to="salons.salon", on_delete=django.db.models.deletion.PROTECT, related_name="platform_referral_code")),
        ], options={"ordering": ["-created_at", "-pk"]}),
        migrations.CreateModel(name="ReferralRegistration", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("touched_at", models.DateTimeField()),
            ("reward_toman", models.PositiveBigIntegerField(default=0)),
            ("reviewed_at", models.DateTimeField(null=True, blank=True)),
            ("decision", models.CharField(max_length=10, choices=[("pending", "در انتظار"), ("approved", "تأیید"), ("rejected", "رد")], default="pending")),
            ("review_note", models.CharField(max_length=300, blank=True)),
            ("reviewed_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=django.db.models.deletion.SET_NULL)),
            ("code", models.ForeignKey(to="platform_admin.referralcode", on_delete=django.db.models.deletion.PROTECT, related_name="registrations")),
            ("salon", models.OneToOneField(to="salons.salon", on_delete=django.db.models.deletion.PROTECT, related_name="platform_referral_registration")),
        ], options={"ordering": ["-created_at", "-pk"]}),
    ]
