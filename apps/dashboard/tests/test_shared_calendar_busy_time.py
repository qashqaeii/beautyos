"""Regression coverage for the shared specialist calendar guard."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db.models import Q
from django.test import SimpleTestCase
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.staff.busy_time import create_busy_time


class SharedCalendarBusyTimeTests(SimpleTestCase):
    def setUp(self):
        self.actor = SimpleNamespace(pk=17, is_authenticated=True, is_active=True)
        self.start = timezone.now() + timedelta(days=2)
        self.end = self.start + timedelta(hours=1)

    @patch("apps.staff.busy_time.SpecialistBusyTime.objects.filter")
    @patch("apps.staff.busy_time.Appointment.objects.filter")
    @patch("apps.staff.busy_time.get_user_model")
    def test_all_workplaces_share_one_active_status_filter(self, user_model, appointments, blocks):
        user_model.return_value.objects.select_for_update.return_value.get.return_value = self.actor
        appointments.return_value.exists.return_value = True
        with self.assertRaises(ValidationError):
            create_busy_time(actor=self.actor, start=self.start, end=self.end)
        args, kwargs = appointments.call_args
        self.assertEqual(len(args), 1)
        identity = args[0]
        self.assertIsInstance(identity, Q)
        self.assertEqual(identity.connector, Q.OR)
        self.assertEqual(len(identity.children), 2)
        self.assertEqual(
            set(kwargs["status__in"]),
            {Appointment.Status.PENDING, Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN},
        )
        self.assertEqual(kwargs["start_at__lt"], self.end)
        self.assertEqual(kwargs["end_at__gt"], self.start)
        blocks.assert_not_called()

    @patch("apps.staff.busy_time.SpecialistBusyTime.objects.create")
    @patch("apps.staff.busy_time.SpecialistBusyTime.objects.filter")
    @patch("apps.staff.busy_time.Appointment.objects.filter")
    @patch("apps.staff.busy_time.get_user_model")
    def test_free_time_can_be_blocked(self, user_model, appointments, blocks, create):
        user_model.return_value.objects.select_for_update.return_value.get.return_value = self.actor
        appointments.return_value.exists.return_value = False
        blocks.return_value.exists.return_value = False
        create.return_value = object()
        result = create_busy_time(actor=self.actor, start=self.start, end=self.end, note="private")
        self.assertIs(result, create.return_value)
        create.assert_called_once_with(user=self.actor, start_at=self.start, end_at=self.end, note="private")
