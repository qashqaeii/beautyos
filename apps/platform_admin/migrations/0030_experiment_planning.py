from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies=[("platform_admin","0029_tracking_link")]
    operations=[migrations.AddField(model_name="growthexperiment",name=key,field=models.PositiveSmallIntegerField(default=5)) for key in ("impact","confidence","ease")]+[
        migrations.AddField(model_name="growthexperiment",name="learnings",field=models.TextField(blank=True,max_length=2000)),
        migrations.AddField(model_name="growthexperiment",name="decision",field=models.CharField(blank=True,max_length=500)),
    ]
