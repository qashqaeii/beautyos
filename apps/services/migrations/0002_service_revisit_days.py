from django.db import migrations, models
from django.core.validators import MinValueValidator, MaxValueValidator

class Migration(migrations.Migration):
    dependencies = [("services", "0001_initial")]
    operations = [
        migrations.AddField(model_name="service", name="revisit_days",
            field=models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(365)], verbose_name="فاصله مراجعه مجدد (روز)", help_text="خالی: بدون دوره اختصاصی")),
    ]
