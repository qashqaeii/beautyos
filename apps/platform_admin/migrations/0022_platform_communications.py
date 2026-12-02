from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0021_workflow_configuration"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="PlatformContactPreference", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("channel", models.CharField(max_length=8, choices=[("sms", "پیامک"), ("email", "ایمیل")])),
            ("destination", models.CharField(max_length=254)),
            ("opted_in", models.BooleanField(default=False)),
            ("evidence", models.CharField(max_length=500)),
            ("user", models.ForeignKey(to=settings.AUTH_USER_MODEL, on_delete=deletion.CASCADE, related_name="platform_contact_preferences")),
            ("recorded_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, on_delete=deletion.SET_NULL, related_name="+")),
        ]),
        migrations.AddConstraint(model_name="platformcontactpreference", constraint=models.UniqueConstraint(fields=["user", "channel"], name="plat_contact_channel_unique")),
        migrations.CreateModel(name="PlatformMessageTemplate", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("title", models.CharField(max_length=120)),
            ("channel", models.CharField(max_length=8, choices=[("sms", "پیامک"), ("email", "ایمیل")])),
            ("subject", models.CharField(max_length=160, blank=True)),
            ("body", models.TextField(max_length=2000)),
        ], options={"ordering": ["-created_at", "-pk"]}),
        migrations.CreateModel(name="PlatformMessage", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("destination", models.CharField(max_length=254)),
            ("subject", models.CharField(max_length=160, blank=True)),
            ("body", models.TextField(max_length=2000)),
            ("scheduled_at", models.DateTimeField(db_index=True)),
            ("status", models.CharField(max_length=12, choices=[("queued", "در صف"), ("canceled", "لغوشده"), ("blocked", "مسدود")], default="queued", db_index=True)),
            ("reason", models.CharField(max_length=300, blank=True)),
            ("preference", models.ForeignKey(to="platform_admin.platformcontactpreference", on_delete=deletion.CASCADE)),
            ("template", models.ForeignKey(to="platform_admin.platformmessagetemplate", on_delete=deletion.PROTECT)),
            ("created_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, on_delete=deletion.SET_NULL)),
        ], options={"ordering": ["-created_at", "-pk"]}),
        migrations.AddConstraint(model_name="platformmessage", constraint=models.UniqueConstraint(fields=["preference", "template", "scheduled_at"], name="plat_message_unique_slot")),
    ]
