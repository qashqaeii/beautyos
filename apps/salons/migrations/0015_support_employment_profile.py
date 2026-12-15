from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("salons", "0014_support_salary_expense")]
    operations = [migrations.CreateModel(name="SupportEmploymentProfile", fields=[
        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
        ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)), ("updated_at", models.DateTimeField(auto_now=True)),
        ("invitation", models.OneToOneField(null=True, blank=True, on_delete=models.SET_NULL, related_name="support_employment", to="salons.saloninvitation")),
        ("member", models.OneToOneField(null=True, blank=True, on_delete=models.PROTECT, related_name="support_employment", to="salons.salonmembership")),
        ("first_name", models.CharField(max_length=60, blank=True)),
        ("last_name", models.CharField(max_length=60, blank=True)),
        ("job_title", models.CharField(max_length=80, blank=True)),
        ("employment_type", models.CharField(max_length=20, choices=[("full_time","تمام‌وقت"),("part_time","پاره‌وقت"),("temporary","موقت")], blank=True)),
        ("start_date", models.DateField(null=True, blank=True)),
        ("agreed_salary_toman", models.PositiveBigIntegerField(null=True, blank=True)),
        ("notes", models.TextField(max_length=1000, blank=True)),
    ])]
