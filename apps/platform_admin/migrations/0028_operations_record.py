from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies=[("platform_admin","0027_support_center"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[migrations.CreateModel(name="OperationsRecord",fields=[
        ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
        ("created_at",models.DateTimeField(auto_now_add=True,db_index=True)),("updated_at",models.DateTimeField(auto_now=True)),
        ("kind",models.CharField(max_length=16,choices=[("incident","رخداد"),("release","انتشار"),("backup","پشتیبان‌گیری"),("restore","آزمون بازیابی"),("privacy","حریم خصوصی"),("config","درخواست تغییر تنظیمات"),("security","بازبینی امنیت"),("health","بررسی سلامت")])),
        ("title",models.CharField(max_length=180)),("severity",models.CharField(max_length=12,choices=[("normal","عادی"),("high","بالا"),("critical","بحرانی")],default="normal")),
        ("evidence",models.TextField(max_length=2000)),("status",models.CharField(max_length=12,choices=[("open","باز"),("closed","بسته")],default="open")),
        ("created_by",models.ForeignKey(to=settings.AUTH_USER_MODEL,null=True,on_delete=deletion.SET_NULL,related_name="+")),
        ("closed_by",models.ForeignKey(to=settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=deletion.SET_NULL,related_name="+")),
        ("closed_at",models.DateTimeField(null=True,blank=True)),("resolution",models.TextField(max_length=2000,blank=True)),
    ],options={"ordering":["-created_at","-pk"]})]
