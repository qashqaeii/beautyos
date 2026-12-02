from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies=[("platform_admin","0024_seo_extended")]
    operations=[
        migrations.CreateModel(name="SocialAccount",fields=[("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),("created_at",models.DateTimeField(auto_now_add=True,db_index=True)),("updated_at",models.DateTimeField(auto_now=True)),
            ("network",models.CharField(max_length=16,choices=[("instagram","اینستاگرام"),("telegram","تلگرام")])),
            ("handle",models.CharField(max_length=100)),("profile_url",models.URLField(max_length=500,blank=True)),("is_active",models.BooleanField(default=True)),
        ],options={"ordering":["network","handle","pk"]}),
        migrations.AddConstraint(model_name="socialaccount",constraint=models.UniqueConstraint(fields=["network","handle"],name="plat_social_account_unique")),
        migrations.CreateModel(name="SocialIdea",fields=[("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),("created_at",models.DateTimeField(auto_now_add=True,db_index=True)),("updated_at",models.DateTimeField(auto_now=True)),
            ("title",models.CharField(max_length=200)),("pillar",models.CharField(max_length=100,blank=True)),("brief",models.TextField(max_length=3000)),
            ("status",models.CharField(max_length=12,choices=[("idea","ایده"),("planned","برنامه‌ریزی"),("used","استفاده‌شده")],default="idea")),
        ],options={"ordering":["-created_at","-pk"]}),
        migrations.CreateModel(name="SocialPostPlan",fields=[("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),("created_at",models.DateTimeField(auto_now_add=True,db_index=True)),("updated_at",models.DateTimeField(auto_now=True)),
            ("account",models.ForeignKey(to="platform_admin.socialaccount",on_delete=deletion.PROTECT)),
            ("idea",models.ForeignKey(to="platform_admin.socialidea",null=True,blank=True,on_delete=deletion.SET_NULL)),
            ("campaign",models.ForeignKey(to="platform_admin.marketingcampaign",null=True,blank=True,on_delete=deletion.SET_NULL)),
            ("title",models.CharField(max_length=200)),("caption",models.TextField(max_length=4000,blank=True)),
            ("format",models.CharField(max_length=16,choices=[("post","پست"),("reel","ریلز"),("story","استوری"),("message","پیام کانال")])),
            ("scheduled_on",models.DateField(db_index=True)),
            ("status",models.CharField(max_length=16,choices=[("draft","پیش‌نویس"),("ready","آماده"),("published","منتشرشده دستی"),("canceled","لغوشده")],default="draft")),
            ("published_url",models.URLField(max_length=500,blank=True)),("published_at",models.DateTimeField(null=True,blank=True)),
        ],options={"ordering":["scheduled_on","pk"]}),
        migrations.CreateModel(name="SocialSnapshot",fields=[("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),("created_at",models.DateTimeField(auto_now_add=True,db_index=True)),("updated_at",models.DateTimeField(auto_now=True)),
            ("post",models.ForeignKey(to="platform_admin.socialpostplan",on_delete=deletion.PROTECT)),("day",models.DateField()),
            ("impressions",models.PositiveBigIntegerField(null=True,blank=True)),("reach",models.PositiveBigIntegerField(null=True,blank=True)),
            ("interactions",models.PositiveBigIntegerField(null=True,blank=True)),("clicks",models.PositiveBigIntegerField(null=True,blank=True)),("evidence",models.CharField(max_length=500)),
        ],options={"ordering":["-day","-pk"]}),
        migrations.AddConstraint(model_name="socialsnapshot",constraint=models.UniqueConstraint(fields=["post","day"],name="plat_social_snapshot_unique")),
        migrations.CreateModel(name="SocialPartner",fields=[("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),("created_at",models.DateTimeField(auto_now_add=True,db_index=True)),("updated_at",models.DateTimeField(auto_now=True)),
            ("name",models.CharField(max_length=160)),("profile_url",models.URLField(max_length=500)),
            ("campaign",models.ForeignKey(to="platform_admin.marketingcampaign",null=True,blank=True,on_delete=deletion.SET_NULL)),
            ("status",models.CharField(max_length=16,choices=[("prospect","پیشنهاد"),("negotiation","مذاکره"),("agreed","توافق"),("completed","پایان"),("canceled","لغو")],default="prospect")),
            ("proposed_cost",models.PositiveBigIntegerField(null=True,blank=True)),("note",models.TextField(max_length=2000,blank=True)),
        ],options={"ordering":["-updated_at","-pk"]}),
    ]
