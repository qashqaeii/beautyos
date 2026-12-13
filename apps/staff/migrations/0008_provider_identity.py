from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("staff", "0007_guest_provider_visit")]
    operations = [
        migrations.AlterField(model_name="staffprofile", name="membership",
            field=models.OneToOneField(to="salons.salonmembership", on_delete=django.db.models.deletion.CASCADE,
                related_name="staff_profile", null=True, blank=True)),
        migrations.AddField(model_name="staffprofile", name="guest",
            field=models.OneToOneField(to="staff.guestprovider", on_delete=django.db.models.deletion.PROTECT,
                related_name="staff_profile", null=True, blank=True)),
        migrations.AddConstraint(model_name="staffprofile",
            constraint=models.CheckConstraint(condition=(models.Q(membership__isnull=False, guest__isnull=True) | models.Q(membership__isnull=True, guest__isnull=False)), name="staff_profile_exactly_one_identity")),
    ]
