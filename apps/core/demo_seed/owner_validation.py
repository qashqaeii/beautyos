"""Read-only consistency checks for the owner-targeted synthetic dataset."""

from django.core.management.base import CommandError

from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.finance.models import Invoice, InvoiceLine, Payment, Refund, AccountMovement, StaffPeriod
from apps.inventory.models import InventoryItem, StockMovement
from apps.commissions.models import CommissionEntry
from apps.staff.models import StaffProfile
from apps.salons.models import SalonSettings
from apps.retention.models import AutomationPolicy, AutomationMessage
from apps.loyalty.models import LoyaltyAccount, transaction_signed_points
from apps.packages.models import CustomerPackage, PackageSessionUse


def validate_owner_seed(salon, customers, historical, *, future=80, packages=60):
    def require(ok, message):
        if not ok:
            raise CommandError("QA integrity: " + message)

    require(Customer.scoped(salon).count() == customers, "customer count")
    require(Appointment.scoped(salon).count() >= historical + future, "appointment count")
    require(StaffProfile.scoped(salon).filter(bio="qa-owner-salon-v1", is_bookable=True).count() == 10, "specialist count")
    cfg = SalonSettings.objects.get(salon=salon)
    require(not cfg.sms_transactional_enabled and not cfg.sms_marketing_enabled, "SMS enabled")
    policy = AutomationPolicy.scoped(salon).get()
    require(not any(getattr(policy, f) for f in ("reminder_enabled", "birthday_enabled", "winback_enabled", "confirmation_enabled", "cancellation_enabled")), "automation enabled")
    require(not AutomationMessage.scoped(salon).filter(status__in=["pending", "claimed"]).exists(), "outbound queue")
    staff_end, customer_end = {}, {}
    for a in Appointment.scoped(salon).select_related("customer", "service", "staff").order_by("start_at", "pk"):
        require(a.customer.salon_id == salon.pk == a.service.salon_id == a.staff.salon_id, "appointment tenant mismatch")
        require(a.end_at > a.start_at, "invalid interval")
        for ends, pk in ((staff_end, a.staff_id), (customer_end, a.customer_id)):
            require(pk not in ends or ends[pk] <= a.start_at, "overlapping appointments")
            ends[pk] = a.end_at
        if a.status == Appointment.Status.COMPLETED:
            require(CommissionEntry.scoped(salon).filter(appointment=a).exists(), "missing commission")
    for inv in Invoice.scoped(salon).prefetch_related("lines", "payments"):
        require(inv.gross_toman == inv.prior_paid_toman + inv.prior_discount_toman + inv.discount_toman + inv.received_toman + inv.balance_at_issue_toman, "invoice balance")
        require(sum(p.paid_amount_toman for p in inv.payments.all()) == inv.received_toman, "invoice receipt mismatch")
        require(sum(line.gross_toman for line in inv.lines.all()) == inv.gross_toman, "invoice line mismatch")
    for p in Payment.scoped(salon).prefetch_related("refunds"):
        require(sum(r.amount_toman for r in p.refunds.all()) <= p.paid_amount_toman, "excess refund")
        if p.paid_amount_toman > 0:
            require(AccountMovement.scoped(salon).filter(source_kind="payment", source_id=p.pk, amount_toman=p.paid_amount_toman).exists(), "unposted receipt")
    for item in InventoryItem.scoped(salon).prefetch_related("movements"):
        net = sum(m.quantity if m.kind == StockMovement.Kind.IN else -m.quantity for m in item.movements.all())
        require(item.quantity == net and net >= 0, "inventory mismatch")
    for period in StaffPeriod.scoped(salon).prefetch_related("payments"):
        require(sum(p.amount_toman for p in period.payments.all()) <= period.amount_toman, "excess payroll")
    for account in LoyaltyAccount.scoped(salon).prefetch_related("transactions"):
        require(sum(transaction_signed_points(t) for t in account.transactions.all()) == account.points_balance, "loyalty mismatch")

    require(CustomerPackage.scoped(salon).count() == packages, "package purchase count")
    for purchase in CustomerPackage.scoped(salon).prefetch_related("uses__appointment"):
        active = [use for use in purchase.uses.all() if use.reversed_at is None]
        require(len(active) == purchase.sessions_used <= purchase.sessions_total, "package session balance")
        require(AccountMovement.scoped(salon).filter(source_kind="package", source_id=purchase.pk, amount_toman=purchase.price_paid_toman).exists(), "unposted package purchase")
        for use in active:
            a = use.appointment
            require(a.customer_id == purchase.customer_id and a.salon_id == salon.pk, "package tenant mismatch")
            require(purchase.purchased_at <= a.start_at and a.end_at <= purchase.expires_at, "package validity")
            require(not InvoiceLine.scoped(salon).filter(appointment=a).exists(), "package double invoice")
            require(not Payment.scoped(salon).filter(appointment=a, paid_amount_toman__gt=0).exists(), "package double receipt")
