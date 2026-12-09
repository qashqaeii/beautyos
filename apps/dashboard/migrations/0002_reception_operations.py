from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def base_fields():
    return [
        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
        ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
        ("updated_at", models.DateTimeField(auto_now=True)),
        ("salon", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="%(app_label)s_%(class)s_set", to="salons.salon")),
    ]


def user_field(related_name=None):
    kwargs = {"related_name": related_name} if related_name else {}
    return models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL, **kwargs)


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0001_receptionlead"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(name="ReceptionDayChecklist", fields=base_fields() + [
            ("user", user_field()), ("day", models.DateField()), ("checked", models.JSONField(blank=True, default=list)),
        ], options={"constraints": [models.UniqueConstraint(fields=("salon", "user", "day"), name="dash_checklist_user_day")]}),
        migrations.CreateModel(name="ReceptionHandover", fields=base_fields() + [
            ("sender", user_field("sent_reception_handovers")), ("recipient", user_field("received_reception_handovers")),
            ("day", models.DateField()), ("note", models.TextField(max_length=2000)),
            ("checklist_snapshot", models.JSONField(blank=True, default=list)), ("received_at", models.DateTimeField(blank=True, null=True)),
        ], options={"indexes": [models.Index(fields=["salon", "recipient", "received_at"], name="dash_handover_inbox_idx")]}),
        migrations.CreateModel(name="ReceptionTask", fields=base_fields() + [
            ("creator", user_field("created_reception_tasks")), ("assignee", user_field("assigned_reception_tasks")),
            ("title", models.CharField(max_length=160)), ("due_on", models.DateField()), ("completed_at", models.DateTimeField(blank=True, null=True)),
        ], options={"indexes": [models.Index(fields=["salon", "assignee", "due_on"], name="dash_task_due_idx")]}),
    ]
