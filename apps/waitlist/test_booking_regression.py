from datetime import datetime, time, timedelta
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from apps.appointments.models import Appointment
from apps.appointments.services.scheduling import SchedulingError
from apps.customers.models import Customer
from apps.salons.models import Salon, SalonMembership
from apps.services.models import Service
from apps.staff.models import StaffProfile, StaffWorkHours
from apps.waitlist.models import WaitlistEntry
from apps.waitlist.booking import book_entry, suggested_slots


class WaitlistBookingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.salon = Salon.objects.create(name="Waitlist QA", slug="waitlist-qa")
        cls.other = Salon.objects.create(name="Other QA", slug="other-waitlist-qa")
        cls.user = get_user_model().objects.create(phone="+989120000021")
        member = SalonMembership.objects.create(salon=cls.salon, user=cls.user, role="specialist")
        cls.staff = StaffProfile.objects.create(salon=cls.salon, membership=member)
        cls.service = Service.objects.create(salon=cls.salon, name="QA service", duration_minutes=30)
        cls.staff.services.add(cls.service)
        cls.customer = Customer.objects.create(salon=cls.salon, full_name="QA customer", phone="+989120000022")
        cls.day = timezone.localdate() + timedelta(days=1)
        cls.start = timezone.make_aware(datetime.combine(cls.day, time(10)))
        StaffWorkHours.objects.create(salon=cls.salon, staff=cls.staff, weekday=(cls.day.weekday()+2)%7, start_time=time(9), end_time=time(17))
        cls.entry = WaitlistEntry.objects.create(salon=cls.salon, customer=cls.customer, service=cls.service, preferred_date=cls.day)

    def book(self):
        return book_entry(salon=self.salon, entry_id=self.entry.pk, staff_id=self.staff.pk, start=self.start, actor=self.user)

    def test_booking_is_linked_and_cannot_repeat(self):
        with patch("apps.retention.automation.queue_appointment_event"):
            appointment = self.book()
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.appointment_id, appointment.pk)
        self.assertEqual(self.entry.status, WaitlistEntry.Status.BOOKED)
        with self.assertRaises(SchedulingError):
            self.book()
        self.assertEqual(Appointment.scoped(self.salon).count(), 1)

    def test_conflict_does_not_close_request(self):
        Appointment.objects.create(salon=self.salon, customer=self.customer, staff=self.staff, service=self.service,
            start_at=self.start, end_at=self.start+timedelta(minutes=30), status=Appointment.Status.CONFIRMED)
        with self.assertRaises(SchedulingError):
            self.book()
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.status, WaitlistEntry.Status.OPEN)
        self.assertIsNone(self.entry.appointment_id)

    def test_other_salon_cannot_book_entry(self):
        with self.assertRaises(WaitlistEntry.DoesNotExist):
            book_entry(salon=self.other, entry_id=self.entry.pk, staff_id=self.staff.pk, start=self.start, actor=self.user)
