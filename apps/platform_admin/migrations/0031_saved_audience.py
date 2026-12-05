from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies=[("platform_admin","0030_experiment_planning"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[migrations.CreateModel(name="SavedAudience",fields=[("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),("created_at",models.DateTimeField(auto_now_add=True)),("updated_at",models.DateTimeField(auto_now=True)),("name",models.CharField(max_length=120)),("criteria",models.JSONField(default=dict)),("created_by",models.ForeignKey(null=True,on_delete=django.db.models.deletion.SET_NULL,related_name="saved_platform_audiences",to=settings.AUTH_USER_MODEL))])]
