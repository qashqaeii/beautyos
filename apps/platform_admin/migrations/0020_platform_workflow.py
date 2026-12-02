from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0019_growth_experiment")]
    operations = [
        migrations.CreateModel(name="PlatformWorkflow", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("name", models.CharField(max_length=160)),
            ("trigger", models.CharField(max_length=20, choices=[("onboarding", "راه‌اندازی ناتمام"), ("renewal", "نزدیک انقضا"), ("recovery", "افت فعالیت")])),
            ("note", models.CharField(max_length=500)),
            ("is_active", models.BooleanField(default=False)),
        ], options={"ordering": ["-created_at", "-pk"]}),
        migrations.CreateModel(name="PlatformWorkflowExecution", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("period_key", models.CharField(max_length=16)),
            ("workflow", models.ForeignKey(to="platform_admin.platformworkflow", on_delete=django.db.models.deletion.PROTECT, related_name="executions")),
            ("salon", models.ForeignKey(to="salons.salon", on_delete=django.db.models.deletion.CASCADE)),
            ("task", models.OneToOneField(to="platform_admin.customersuccesstask", on_delete=django.db.models.deletion.PROTECT)),
        ], options={"ordering": ["-created_at", "-pk"]}),
        migrations.AddConstraint(model_name="platformworkflowexecution", constraint=models.UniqueConstraint(fields=["workflow", "salon", "period_key"], name="plat_workflow_period_unique")),
    ]
