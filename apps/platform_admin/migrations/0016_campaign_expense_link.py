from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0015_registration_attribution"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [migrations.CreateModel(name="CampaignExpenseLink", fields=[
        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
        ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
        ("updated_at", models.DateTimeField(auto_now=True)),
        ("expense", models.OneToOneField(to="platform_admin.platformexpense", on_delete=django.db.models.deletion.PROTECT, related_name="campaign_link")),
        ("campaign", models.ForeignKey(to="platform_admin.marketingcampaign", on_delete=django.db.models.deletion.PROTECT, related_name="expense_links")),
        ("recorded_by", models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, on_delete=django.db.models.deletion.SET_NULL)),
    ])]
