"""Cross-salon booking guards must use the specialist's global identity."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.appointments.services.scheduling import has_overlap


class CrossSalonOverlapTests(SimpleTestCase):
    def setUp(self):
        self.salon = SimpleNamespace(pk=101)
        self.staff = SimpleNamespace(pk=11, salon_id=self.salon.pk)
        self.start = timezone.now() + timedelta(days=3)
        self.end = self.start + timedelta(hours=1)

    @patch("apps.staff.travel.travel_minutes_for", return_value=0)
    @patch("apps.staff.travel.SpecialistBusyTime.objects.filter")
    @patch("apps.staff.travel.specialist_user_id", return_value=77)
    @patch("apps.staff.travel.specialist_profile_ids", return_value=[11, 22])
    @patch("apps.staff.travel.Appointment.objects.filter")
    @patch("apps.appointments.services.scheduling.StaffProfile.scoped")
    def test_other_salon_appointment_blocks_booking(self, scoped, appointments, ids, user_id, blocks, travel):
        scoped.return_value.filter.return_value.first.return_value = self.staff
        appointments.return_value.values_list.return_value = [(self.start, self.end, 202)]
        self.assertTrue(has_overlap(self.salon, self.staff.pk, self.start, self.end))
        kwargs = appointments.call_args.kwargs
        self.assertEqual(kwargs["staff_id__in"], [11, 22])
        self.assertEqual(kwargs["start_at__lt"], self.end + timedelta(days=1))
        self.assertEqual(kwargs["end_at__gt"], self.start - timedelta(days=1))
        self.assertEqual(set(kwargs["status__in"]), {
            Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN,
        })
        blocks.assert_not_called()

    @patch("apps.staff.travel.travel_minutes_for", return_value=0)
    @patch("apps.staff.travel.SpecialistBusyTime.objects.filter")
    @patch("apps.staff.travel.specialist_user_id", return_value=77)
    @patch("apps.staff.travel.specialist_profile_ids", return_value=[11, 22])
    @patch("apps.staff.travel.Appointment.objects.filter")
    @patch("apps.appointments.services.scheduling.StaffProfile.scoped")
    def test_private_block_prevents_salon_booking_without_exposing_details(self, scoped, appointments, ids, user_id, blocks, travel):
        scoped.return_value.filter.return_value.first.return_value = self.staff
        appointments.return_value.values_list.return_value = []
        blocks.return_value.values_list.return_value = [(self.start, self.end, None, None)]
        self.assertTrue(has_overlap(self.salon, self.staff.pk, self.start, self.end))
        blocks.assert_called_once_with(user_id=77, start_at__lt=self.end + timedelta(days=1), end_at__gt=self.start - timedelta(days=1))

    @patch("apps.staff.travel.travel_minutes_for", return_value=0)
    @patch("apps.staff.travel.SpecialistBusyTime.objects.filter")
    @patch("apps.staff.travel.specialist_user_id", return_value=77)
    @patch("apps.staff.travel.specialist_profile_ids", return_value=[11, 22])
    @patch("apps.staff.travel.Appointment.objects.filter")
    @patch("apps.appointments.services.scheduling.StaffProfile.scoped")
    def test_free_across_all_workplaces_is_available(self, scoped, appointments, ids, user_id, blocks, travel):
        scoped.return_value.filter.return_value.first.return_value = self.staff
        appointments.return_value.values_list.return_value = []
        blocks.return_value.values_list.return_value = []
        self.assertFalse(has_overlap(self.salon, self.staff.pk, self.start, self.end))

    @patch("apps.appointments.services.scheduling.StaffProfile.scoped")
    def test_foreign_or_deleted_profile_fails_closed(self, scoped):
        scoped.return_value.filter.return_value.first.return_value = None
        self.assertTrue(has_overlap(self.salon, 999, self.start, self.end))
