from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("dashboard", "0002_reception_operations")]
    operations = [
        migrations.AddField(model_name="receptiontask", name="due_time", field=models.TimeField(blank=True, null=True)),
        migrations.AddField(model_name="receptiontask", name="priority", field=models.PositiveSmallIntegerField(choices=[(1, "عادی"), (2, "مهم"), (3, "فوری")], default=1)),
        migrations.AddField(model_name="receptiontask", name="description", field=models.TextField(blank=True, default="", max_length=1000)),
    ]
