from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("staff", "0002_staffprofile_calendar_color")]
    operations = [
        migrations.CreateModel(
            name="SpecialistTask",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("title", models.CharField(max_length=160)),
                ("due_date", models.DateField(blank=True, null=True)),
                ("completed", models.BooleanField(default=False)),
                ("salon", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="%(app_label)s_%(class)s_set", to="salons.salon")),
                ("staff", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="personal_tasks", to="staff.staffprofile")),
            ],
            options={"ordering": ["completed", "due_date", "-pk"], "indexes": [models.Index(fields=["salon", "staff", "completed"], name="staff_task_owner_idx")]},
        ),
    ]
