from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0005_receptionlead_follow_up_time")]
    operations = [
        migrations.AddField(model_name="receptionlead", name="event_date", field=models.DateField(null=True, blank=True)),
        migrations.AddField(model_name="receptionlead", name="budget_toman", field=models.PositiveBigIntegerField(null=True, blank=True)),
        migrations.AddField(model_name="receptionlead", name="quoted_price_toman", field=models.PositiveBigIntegerField(null=True, blank=True)),
        migrations.AddField(model_name="receptionlead", name="close_reason", field=models.CharField(max_length=500, blank=True, default="")),
        migrations.AddField(model_name="receptionlead", name="followup_history", field=models.JSONField(default=list, blank=True)),
        migrations.AddField(model_name="receptionlead", name="responsible_member", field=models.ForeignKey("salons.salonmembership", null=True, blank=True, on_delete=django.db.models.deletion.SET_NULL, related_name="assigned_reception_leads")),
    ]
