from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0014_marketing_channel")]
    operations = [
        migrations.CreateModel(name="RegistrationAttribution", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("touched_at", models.DateTimeField(db_index=True)),
            ("source", models.CharField(max_length=80)),
            ("medium", models.CharField(max_length=100, blank=True)),
            ("campaign_code", models.CharField(max_length=80)),
            ("salon", models.OneToOneField(to="salons.salon", on_delete=django.db.models.deletion.CASCADE, related_name="registration_attribution")),
            ("campaign", models.ForeignKey(to="platform_admin.marketingcampaign", on_delete=django.db.models.deletion.PROTECT, related_name="registrations")),
            ("channel", models.ForeignKey(to="platform_admin.marketingchannel", on_delete=django.db.models.deletion.PROTECT, related_name="registrations")),
        ], options={"ordering": ["-created_at", "-pk"]}),
    ]
