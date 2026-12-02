from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies=[("platform_admin","0026_product_roadmap"),migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations=[
        migrations.AddField(model_name="supportticket",name="assigned_to",field=models.ForeignKey(to=settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=deletion.SET_NULL,related_name="assigned_platform_tickets")),
        migrations.AddField(model_name="supportticket",name="first_staff_reply_at",field=models.DateTimeField(null=True,blank=True)),
        migrations.AddField(model_name="supportticket",name="first_staff_reply_by",field=models.ForeignKey(to=settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=deletion.SET_NULL,related_name="+")),
        migrations.AddField(model_name="supportticket",name="first_resolved_at",field=models.DateTimeField(null=True,blank=True)),
        migrations.CreateModel(name="SupportKnowledge",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("created_at",models.DateTimeField(auto_now_add=True,db_index=True)),("updated_at",models.DateTimeField(auto_now=True)),
            ("title",models.CharField(max_length=180)),("kind",models.CharField(max_length=12,choices=[("guide","راهنما"),("faq","سؤال متداول")],default="guide")),
            ("body",models.TextField(max_length=10000)),("is_active",models.BooleanField(default=False)),
        ],options={"ordering":["-updated_at","-pk"]}),
    ]
