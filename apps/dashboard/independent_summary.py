"""Independent specialist home with the same account-scoped agenda as salon staff."""
from django.utils import timezone

from apps.dashboard.specialist_agenda import dashboard_agenda
from apps.staff.models import SpecialistCustomer, SpecialistLocation
from apps.staff.personal_finance import summary


def build_summary(user, location=""):
    agenda = dashboard_agenda(user, timezone.localdate(), location, independent=True)
    return {
        "global_overview": agenda,
        "today_count": agenda["counts"]["salon"] + agenda["counts"]["personal"],
        "location_count": SpecialistLocation.objects.filter(user=user, is_active=True).count(),
        "customer_count": SpecialistCustomer.objects.filter(user=user, is_active=True).count(),
        "received": summary(user)["received"],
    }
