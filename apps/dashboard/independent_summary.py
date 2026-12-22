"""Account-scoped independent specialist overview, without exposing salon customers."""
from django.db.models import Q
from django.utils import timezone
from apps.appointments.models import Appointment
from apps.dashboard.role_services import day_bounds
from apps.staff.models import StaffProfile, SpecialistCustomer, SpecialistLocation, SpecialistPersonalAppointment
from apps.staff.personal_finance import summary


def build_summary(user):
    start, end = day_bounds(timezone.localdate())
    profiles = StaffProfile.objects.filter(
        Q(membership__user=user, membership__is_active=True, salon__is_active=True)
        | Q(guest__specialist_link__user=user,
            guest__specialist_link__specialist_accepted_at__isnull=False,
            guest__specialist_link__salon_accepted_at__isnull=False,
            guest__specialist_link__revoked_at__isnull=True)
    ).values("pk")
    personal = SpecialistPersonalAppointment.objects.filter(
        user=user, is_cancelled=False, start_at__lt=end, end_at__gt=start
    ).select_related("customer", "service", "location")
    salon = Appointment.objects.filter(
        staff_id__in=profiles, start_at__lt=end, end_at__gt=start,
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED,
                    Appointment.Status.CHECKED_IN, Appointment.Status.COMPLETED]
    ).select_related("salon")
    schedule = [
        {"start": row.start_at, "title": row.customer.full_name,
         "subtitle": row.service.name + " · " + row.location.name}
        for row in personal
    ] + [
        {"start": row.start_at, "title": row.salon.name,
         "subtitle": "نوبت سالن · " + row.get_status_display()}
        for row in salon
    ]
    schedule.sort(key=lambda item: item["start"])
    return {
        "today_count": len(schedule),
        "location_count": SpecialistLocation.objects.filter(user=user, is_active=True).count(),
        "customer_count": SpecialistCustomer.objects.filter(user=user, is_active=True).count(),
        "received": summary(user)["received"],
        "schedule": schedule[:12],
    }
