from django.db import migrations, models

ROLES = [("owner", "مالک"), ("manager", "مدیر"), ("receptionist", "منشی"),
         ("specialist", "متخصص"), ("support", "نیروی خدماتی")]

class Migration(migrations.Migration):
    dependencies = [("salons", "0011_salon_workspace_tier")]
    operations = [
        migrations.AlterField(model_name="salonmembership", name="role",
            field=models.CharField(max_length=20, choices=ROLES, default="owner")),
        migrations.AlterField(model_name="saloninvitation", name="role",
            field=models.CharField(max_length=20, choices=ROLES, default="receptionist")),
    ]
