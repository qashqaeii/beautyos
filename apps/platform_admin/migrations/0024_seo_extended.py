from django.db import migrations, models
import django.db.models.deletion as deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0023_seo_workspace")]
    operations = [
        migrations.CreateModel(name="ContentLanding", fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("created_at",models.DateTimeField(auto_now_add=True,db_index=True)),("updated_at",models.DateTimeField(auto_now=True)),
            ("title",models.CharField(max_length=200)),("slug",models.SlugField(max_length=120,unique=True,allow_unicode=True)),
            ("description",models.CharField(max_length=320)),("body",models.TextField(max_length=15000)),
            ("is_published",models.BooleanField(default=False)),("campaign",models.ForeignKey(to="platform_admin.marketingcampaign",null=True,blank=True,on_delete=deletion.SET_NULL)),
        ]),
        migrations.CreateModel(name="SEOCompetitor",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("created_at",models.DateTimeField(auto_now_add=True,db_index=True)),("updated_at",models.DateTimeField(auto_now=True)),
            ("name",models.CharField(max_length=120)),("url",models.URLField(max_length=500)),("observed_on",models.DateField()),
            ("evidence",models.TextField(max_length=2000)),("strengths",models.TextField(max_length=2000,blank=True)),("gaps",models.TextField(max_length=2000,blank=True)),
        ],options={"ordering":["-observed_on","-pk"]}),
        migrations.CreateModel(name="SEOReportRow",fields=[
            ("id",models.BigAutoField(auto_created=True,primary_key=True,serialize=False,verbose_name="ID")),
            ("created_at",models.DateTimeField(auto_now_add=True,db_index=True)),("updated_at",models.DateTimeField(auto_now=True)),
            ("source",models.CharField(max_length=8,choices=[("gsc","سرچ کنسول"),("ga4","آنالیتیکس")])),
            ("property_key",models.CharField(max_length=200)),("day",models.DateField()),("path",models.CharField(max_length=500)),
            ("visits",models.PositiveBigIntegerField()),("impressions",models.PositiveBigIntegerField(null=True,blank=True)),
            ("position",models.DecimalField(max_digits=10,decimal_places=3,null=True,blank=True)),("conversions",models.PositiveBigIntegerField(null=True,blank=True)),
            ("evidence",models.CharField(max_length=300)),
        ],options={"ordering":["-day","path","pk"]}),
        migrations.AddConstraint(model_name="seoreportrow",constraint=models.UniqueConstraint(fields=["source","property_key","day","path"],name="plat_seo_report_unique")),
    ]
