from django.db import migrations, models
from django.db.models.deletion import PROTECT
from django.utils import timezone


def link_existing_payments(apps, schema_editor):
    Payment = apps.get_model("salons", "SupportSalaryPayment")
    Expense = apps.get_model("expenses", "Expense")
    alias = schema_editor.connection.alias
    for payment in Payment.objects.using(alias).filter(expense__isnull=True).select_related("salary__member__user").iterator(chunk_size=500):
        member = payment.salary.member
        paid_on = timezone.localtime(payment.created_at).date() if timezone.is_aware(payment.created_at) else payment.created_at.date()
        expense = Expense.objects.using(alias).create(
            salon_id=member.salon_id, category="payroll",
            amount_toman=payment.amount_toman, expense_date=paid_on,
            description=("حقوق نیروی خدماتی: " + (member.user.full_name or str(member.user.phone)) + " — پرداخت #" + str(payment.pk))[:255],
        )
        Payment.objects.using(alias).filter(pk=payment.pk).update(expense_id=expense.pk)


class Migration(migrations.Migration):
    dependencies = [("salons", "0013_support_employment"), ("expenses", "0001_initial")]
    operations = [
        migrations.AddField(model_name="supportsalarypayment", name="expense",
            field=models.OneToOneField(null=True, on_delete=PROTECT, related_name="support_salary_payment", to="expenses.expense")),
        # Financial records must not be silently removed by rolling back a migration.
        migrations.RunPython(link_existing_payments),
        migrations.AlterField(model_name="supportsalarypayment", name="expense",
            field=models.OneToOneField(on_delete=PROTECT, related_name="support_salary_payment", to="expenses.expense")),
    ]
