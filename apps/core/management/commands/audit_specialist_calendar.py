"""Read-only, aggregate preflight for existing specialist scheduling conflicts."""
import json
from datetime import timedelta
from heapq import merge
from itertools import groupby
from operator import itemgetter

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.staff.models import SpecialistBusyTime


ACTIVE_STATUSES = (
    Appointment.Status.PENDING,
    Appointment.Status.CONFIRMED,
    Appointment.Status.CHECKED_IN,
)


def audit_calendar(*, start, end):
    """Check current/future intervals, including historical staff affiliations.

    Only account-level aggregate counts leave this function. We stream sorted
    querysets and hold only the current account's latest ends per venue.
    No booking or identity record is modified.
    """
    appointments = Appointment.objects.filter(
        status__in=ACTIVE_STATUSES, start_at__lt=end, end_at__gt=start,
    )
    formal = appointments.filter(staff__membership__isnull=False).order_by(
        "staff__membership__user_id", "start_at", "end_at",
    ).values_list("staff__membership__user_id", "start_at", "end_at", "salon_id")
    guest = appointments.filter(
        staff__membership__isnull=True,
        staff__guest__specialist_link__salon_accepted_at__isnull=False,
        staff__guest__specialist_link__specialist_accepted_at__isnull=False,
        staff__guest__specialist_link__revoked_at__isnull=True,
    ).order_by(
        "staff__guest__specialist_link__user_id", "start_at", "end_at",
    ).values_list("staff__guest__specialist_link__user_id", "start_at", "end_at", "salon_id")
    blocks = SpecialistBusyTime.objects.filter(
        start_at__lt=end, end_at__gt=start,
    ).order_by("user_id", "start_at", "end_at").values_list(
        "user_id", "start_at", "end_at",
    )
    # A personal appointment already owns a busy-time row; count it once.
    rows = merge(
        formal.iterator(chunk_size=2000),
        guest.iterator(chunk_size=2000),
        ((user_id, left, right, None) for user_id, left, right in blocks.iterator(chunk_size=2000)),
        key=itemgetter(0, 1, 2),
    )
    report = dict.fromkeys((
        "accounts_examined", "salon_appointments", "personal_blocks",
        "accounts_with_conflicts", "salon_overlap_accounts",
        "cross_salon_overlap_accounts", "salon_personal_overlap_accounts",
        "personal_overlap_accounts",
    ), 0)
    for _, account_rows in groupby(rows, key=itemgetter(0)):
        report["accounts_examined"] += 1
        latest_salon = latest_block = None
        venue_ends = {}
        flags = set()
        for _, left, right, venue in account_rows:
            if venue is None:
                report["personal_blocks"] += 1
                if latest_block is not None and latest_block > left:
                    flags.add("personal_overlap_accounts")
                if latest_salon is not None and latest_salon > left:
                    flags.add("salon_personal_overlap_accounts")
                latest_block = max(latest_block, right) if latest_block is not None else right
            else:
                report["salon_appointments"] += 1
                if latest_salon is not None and latest_salon > left:
                    flags.add("salon_overlap_accounts")
                    if any(other != venue and last > left for other, last in venue_ends.items()):
                        flags.add("cross_salon_overlap_accounts")
                if latest_block is not None and latest_block > left:
                    flags.add("salon_personal_overlap_accounts")
                latest_salon = max(latest_salon, right) if latest_salon is not None else right
                venue_ends[venue] = max(venue_ends.get(venue, right), right)
        if flags:
            report["accounts_with_conflicts"] += 1
            for flag in flags:
                report[flag] += 1
    return report


class Command(BaseCommand):
    help = "Read-only aggregate overlap audit for existing specialist bookings; no PII."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=30, help="Future lookahead (1–365 days).")
        parser.add_argument("--strict", action="store_true", help="Exit nonzero when any account has an overlap.")

    def handle(self, *args, **options):
        days = options["days"]
        if not 1 <= days <= 365:
            raise CommandError("--days must be between 1 and 365.")
        start = timezone.now()
        report = audit_calendar(start=start, end=start + timedelta(days=days))
        self.stdout.write(json.dumps({"days": days, **report}, sort_keys=True))
        if options["strict"] and report["accounts_with_conflicts"]:
            raise CommandError("Existing calendar overlaps require review; no data changed.")
