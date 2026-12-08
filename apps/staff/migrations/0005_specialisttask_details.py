from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("staff", "0004_specialistrequest")]
    operations = [
        migrations.AddField(model_name="specialisttask", name="priority", field=models.CharField(max_length=10, choices=[("low", "پایین"), ("normal", "معمولی"), ("high", "بالا")], default="normal")),
        migrations.AddField(model_name="specialisttask", name="kind", field=models.CharField(max_length=10, choices=[("personal", "شخصی"), ("customer", "پیگیری مشتری"), ("work", "امور کاری"), ("material", "مواد مصرفی"), ("other", "سایر")], default="personal")),
        migrations.AddField(model_name="specialisttask", name="description", field=models.TextField(blank=True, max_length=2000)),
        migrations.AddField(model_name="specialisttask", name="reminder_time", field=models.TimeField(null=True, blank=True)),
    ]
