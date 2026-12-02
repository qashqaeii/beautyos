from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("platform_admin", "0016_campaign_expense_link")]
    operations = [
        migrations.CreateModel(name="SubscriptionCoupon", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("code", models.SlugField(max_length=60, unique=True)),
            ("kind", models.CharField(max_length=10, choices=[("percent", "درصدی"), ("fixed", "مبلغ ثابت")])),
            ("value", models.PositiveBigIntegerField()),
            ("starts_on", models.DateField()),
            ("ends_on", models.DateField()),
            ("max_uses", models.PositiveIntegerField()),
            ("is_active", models.BooleanField(default=True)),
            ("plan", models.ForeignKey(to="platform_admin.subscriptionplan", null=True, blank=True, on_delete=django.db.models.deletion.PROTECT)),
            ("campaign", models.ForeignKey(to="platform_admin.marketingcampaign", null=True, blank=True, on_delete=django.db.models.deletion.PROTECT)),
        ], options={"ordering": ["-created_at", "-pk"]}),
        migrations.AddConstraint(model_name="subscriptioncoupon", constraint=models.CheckConstraint(condition=models.Q(ends_on__gte=models.F("starts_on"), max_uses__gte=1, value__gte=1), name="plat_coupon_valid")),
        migrations.AddConstraint(model_name="subscriptioncoupon", constraint=models.CheckConstraint(condition=models.Q(kind="fixed") | models.Q(kind="percent", value__lte=99), name="plat_coupon_kind_value")),
        migrations.CreateModel(name="CouponRedemption", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ("updated_at", models.DateTimeField(auto_now=True)),
            ("original_toman", models.PositiveBigIntegerField()),
            ("discount_toman", models.PositiveBigIntegerField()),
            ("coupon", models.ForeignKey(to="platform_admin.subscriptioncoupon", on_delete=django.db.models.deletion.PROTECT, related_name="redemptions")),
            ("order", models.OneToOneField(to="platform_admin.platformsubscriptionorder", on_delete=django.db.models.deletion.PROTECT, related_name="coupon_redemption")),
        ]),
        migrations.AddConstraint(model_name="couponredemption", constraint=models.CheckConstraint(condition=models.Q(discount_toman__gt=0, original_toman__gt=models.F("discount_toman")), name="plat_coupon_discount_valid")),
    ]
