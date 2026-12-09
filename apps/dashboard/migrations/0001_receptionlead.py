from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True
    dependencies = [("salons", "0001_initial")]
    operations = [
        migrations.CreateModel(
            name="ReceptionLead",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("name", models.CharField(max_length=120)),
                ("phone", models.CharField(blank=True, max_length=16)),
                ("contact_handle", models.CharField(blank=True, max_length=120)),
                ("source", models.CharField(choices=[("phone","تلفن"),("instagram","اینستاگرام"),("whatsapp","واتساپ"),("website","وب‌سایت"),("referral","معرفی"),("walk_in","حضوری")], max_length=16)),
                ("status", models.CharField(choices=[("new","درخواست جدید"),("consulted","مشاوره انجام شد"),("quoted","قیمت اعلام شد"),("booked","رزرو شد"),("closed","مختومه")], default="new", max_length=16)),
                ("requested_service", models.CharField(max_length=120)),
                ("notes", models.TextField(blank=True, max_length=1000)),
                ("follow_up_on", models.DateField(blank=True, null=True)),
                ("appointment_id_ref", models.PositiveBigIntegerField(blank=True, null=True)),
                ("salon", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="%(app_label)s_%(class)s_set", to="salons.salon")),
            ],
            options={"indexes":[models.Index(fields=["salon","status","follow_up_on"],name="dash_lead_due_idx")]},
        ),
    ]
