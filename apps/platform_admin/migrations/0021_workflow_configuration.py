from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0020_platform_workflow"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.AddField(model_name="platformworkflow", name="audience", field=models.CharField(max_length=12, choices=[("all", "همه"), ("paid", "خریداران"), ("unpaid", "بدون خرید تأییدشده")], default="all")),
        migrations.AddField(model_name="platformworkflow", name="due_days", field=models.PositiveSmallIntegerField(default=1)),
        migrations.AddField(model_name="platformworkflow", name="cooldown_days", field=models.PositiveSmallIntegerField(default=30)),
        migrations.AddField(model_name="platformworkflow", name="batch_limit", field=models.PositiveSmallIntegerField(default=100)),
        migrations.AddField(model_name="platformworkflow", name="owner", field=models.ForeignKey(to=settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=django.db.models.deletion.SET_NULL)),
        migrations.AddConstraint(model_name="platformworkflow", constraint=models.CheckConstraint(condition=models.Q(due_days__lte=30, cooldown_days__gte=1, cooldown_days__lte=365, batch_limit__gte=1, batch_limit__lte=100), name="plat_workflow_bounds")),
    ]
