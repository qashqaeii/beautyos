from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies=[("platform_admin","0025_social_workspace"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[
        migrations.CreateModel(name="ProductRoadmapItem",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("created_at",models.DateTimeField(auto_now_add=True,db_index=True)),("updated_at",models.DateTimeField(auto_now=True)),
            ("title",models.CharField(max_length=200)),("problem",models.TextField(max_length=3000)),("evidence",models.TextField(max_length=2000)),
            ("reach",models.PositiveIntegerField()),("impact",models.PositiveSmallIntegerField(choices=[(1,"کم"),(2,"متوسط"),(3,"زیاد")])),
            ("confidence",models.PositiveSmallIntegerField()),("effort",models.PositiveIntegerField()),
            ("status",models.CharField(max_length=16,choices=[("idea","پیشنهاد"),("planned","برنامه‌ریزی"),("doing","در حال اجرا"),("done","انجام‌شده"),("rejected","ردشده")],default="idea")),
            ("target_on",models.DateField(null=True,blank=True)),("owner",models.ForeignKey(to=settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=deletion.SET_NULL)),
        ],options={"ordering":["-created_at","-pk"]}),
        migrations.AddConstraint(model_name="productroadmapitem",constraint=models.CheckConstraint(condition=models.Q(impact__gte=1,impact__lte=3,confidence__lte=100,effort__gte=1),name="plat_roadmap_valid_inputs")),
    ]
