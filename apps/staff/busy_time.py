"""Owner-only private calendar blocks, serialized with appointment creation."""
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.staff.models import SpecialistBusyTime


@transaction.atomic
def create_busy_time(*, actor, start, end, note=""):
    if not actor.is_authenticated or not actor.is_active:
        raise PermissionDenied
    if timezone.is_naive(start) or timezone.is_naive(end) or end <= start or start < timezone.now():
        raise ValidationError("بازه زمانی معتبر نیست.")
    if len(note) > 250:
        raise ValidationError("یادداشت بیش از حد طولانی است.")
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    # Apply the active-status filter to *both* membership and accepted-guest
    # appointments. Cancelled/completed bookings must not block personal time.
    identity = (
        Q(staff__membership__user_id=actor.pk)
        | Q(
            staff__guest__specialist_link__user_id=actor.pk,
            staff__guest__specialist_link__specialist_accepted_at__isnull=False,
            staff__guest__specialist_link__salon_accepted_at__isnull=False,
            staff__guest__specialist_link__revoked_at__isnull=True,
        )
    )
    if Appointment.objects.filter(
        identity,
        status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN],
        start_at__lt=end, end_at__gt=start,
    ).exists() or SpecialistBusyTime.objects.filter(user=actor, start_at__lt=end, end_at__gt=start).exists():
        raise ValidationError("این بازه با برنامه دیگری تداخل دارد.")
    return SpecialistBusyTime.objects.create(user=actor, start_at=start, end_at=end, note=note.strip())


@transaction.atomic
def remove_busy_time(*, actor, block_id):
    if not actor.is_authenticated or not actor.is_active:
        raise PermissionDenied
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    if SpecialistBusyTime.objects.filter(user=actor, pk=block_id, specialistpersonalappointment__isnull=False).exists():
        raise ValidationError("این زمان متعلق به نوبت شخصی است؛ ابتدا نوبت را لغو کنید.")
    deleted, _ = SpecialistBusyTime.objects.filter(user=actor, pk=block_id).delete()
    if not deleted:
        raise PermissionDenied
