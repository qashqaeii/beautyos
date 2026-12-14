from datetime import time, timedelta, datetime

import pytest
from django.utils import timezone

from apps.staff.models import StaffProfile, StaffTimeOff, StaffWorkHours
from apps.appointments.services.scheduling import iter_day_slots, staff_is_available, SchedulingError


@pytest.mark.django_db
def test_hourly_leave_blocks_only_overlapping_slots(salon, owner_membership):
    staff, _ = StaffProfile.objects.get_or_create(salon=salon, membership=owner_membership)
    day = timezone.localdate() + timedelta(days=2)
    StaffWorkHours.objects.update_or_create(salon=salon, staff=staff, weekday=(day.weekday()+2)%7, defaults={"start_time":time(9), "end_time":time(17), "is_closed":False})
    StaffTimeOff.objects.create(salon=salon, staff=staff, start_date=day, end_date=day, start_time=time(11), end_time=time(12))
    at = lambda h: timezone.make_aware(datetime.combine(day, time(h)))
    staff_is_available(staff, at(10), at(11))
    staff_is_available(staff, at(12), at(13))
    with pytest.raises(SchedulingError):
        staff_is_available(staff, at(11), at(12))
    slots = list(iter_day_slots(staff, day, 60))
    assert at(10) in slots and at(12) in slots and at(11) not in slots
    StaffTimeOff.objects.create(salon=salon, staff=staff, start_date=day, end_date=day)
    assert not list(iter_day_slots(staff, day, 60))
