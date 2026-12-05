from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [("platform_admin","0028_operations_record"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [migrations.CreateModel(name="TrackingLink", fields=[
        ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
        ("created_at",models.DateTimeField(auto_now_add=True,db_index=True)),
        ("updated_at",models.DateTimeField(auto_now=True)),
        ("title",models.CharField(max_length=150)),
        ("url",models.TextField()),
        ("fingerprint",models.CharField(max_length=64,unique=True)),
        ("source",models.CharField(max_length=80)),
        ("medium",models.CharField(max_length=100)),
        ("campaign_code",models.CharField(max_length=80)),
        ("created_by",models.ForeignKey(null=True,on_delete=django.db.models.deletion.SET_NULL,related_name="+",to=settings.AUTH_USER_MODEL)),
    ],options={"ordering":["-created_at","-pk"]})]
