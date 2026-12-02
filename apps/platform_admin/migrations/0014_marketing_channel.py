from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0013_marketing_campaign")]
    operations = [
        migrations.CreateModel(name="MarketingChannel", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("name", models.CharField(max_length=100)),
            ("code", models.SlugField(max_length=80, unique=True)),
            ("kind", models.CharField(max_length=16, choices=[("paid", "پرداختی"), ("organic", "ارگانیک"), ("partner", "همکاری"), ("other", "سایر")])),
            ("is_active", models.BooleanField(default=True)),
            ("note", models.CharField(max_length=300, blank=True)),
        ], options={"ordering": ["name", "pk"]}),
        migrations.AddField(model_name="marketingcampaign", name="channel_ref", field=models.ForeignKey(null=True, blank=True, on_delete=django.db.models.deletion.PROTECT, related_name="campaigns", to="platform_admin.marketingchannel")),
    ]
