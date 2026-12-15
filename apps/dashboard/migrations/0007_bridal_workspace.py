from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [("dashboard", "0006_receptionlead_crm_details"), ("services", "0001_initial"), ("customers", "0001_initial")]
    operations = [
        migrations.CreateModel(name="BridalPackage", fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("salon", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="%(app_label)s_%(class)s_set", to="salons.salon")),
                ("name", models.CharField(max_length=120)),
                ("description", models.TextField(blank=True, max_length=2000)),
                ("price_toman", models.PositiveBigIntegerField()),
                ("services", models.ManyToManyField(related_name="bridal_packages", to="services.service")),
                ("is_active", models.BooleanField(default=True)),
            ], options={"ordering":["name","pk"],"constraints":[models.UniqueConstraint(fields=("salon","name"),name="unique_bridal_package_name")]}),
        migrations.CreateModel(name="BridalCase", fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("salon", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="%(app_label)s_%(class)s_set", to="salons.salon")),
                ("customer", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="bridal_cases", to="customers.customer")),
                ("lead", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="bridal_case", to="dashboard.receptionlead")),
                ("package", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="cases", to="dashboard.bridalpackage")),
                ("package_snapshot", models.JSONField(default=dict, blank=True)),
                ("event_date", models.DateField()),
                ("ready_time", models.TimeField(null=True, blank=True)),
                ("agreed_price_toman", models.PositiveBigIntegerField()),
                ("status", models.CharField(max_length=20, default="consultation", choices=[("consultation","مشاوره"),("agreed","توافق اولیه"),("preparing","در حال آماده‌سازی"),("completed","تکمیل شده"),("cancelled","لغو شده")])),
                ("notes", models.TextField(blank=True,max_length=3000)),
            ], options={"ordering":["event_date","pk"]}),
    ]
