from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from apps.salons.models import Salon, SalonMembership
from apps.customers.models import Customer
from apps.dashboard.models import ReceptionDayChecklist, ReceptionTask, ReceptionHandover


class ReceptionRegressionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.salon = Salon.objects.create(name="Reception QA A", slug="reception-qa-a")
        cls.other = Salon.objects.create(name="Reception QA B", slug="reception-qa-b")
        User = get_user_model()
        cls.user = User.objects.create(phone="+989120000001", full_name="Reception QA")
        cls.peer = User.objects.create(phone="+989120000002", full_name="Peer QA")
        cls.specialist = User.objects.create(phone="+989120000003", full_name="Specialist QA")
        for user, salon, role in [(cls.user,cls.salon,"receptionist"),(cls.peer,cls.other,"receptionist"),(cls.specialist,cls.salon,"specialist")]:
            SalonMembership.objects.create(user=user,salon=salon,role=role)
        Customer.objects.create(salon=cls.salon,full_name="Shared QA local",phone="+989120000011")
        Customer.objects.create(salon=cls.other,full_name="Shared QA foreign",phone="+989120000012")

    def setUp(self):
        self.client.force_login(self.user)

    def test_customer_fragment_is_scoped_and_private(self):
        response = self.client.get(reverse("dashboard:reception_customer_preview"), {"customer_q":"Shared QA"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response,"Shared QA local")
        self.assertNotContains(response,"Shared QA foreign")
        self.assertEqual(response["X-Reception-Salon"],str(self.salon.pk))
        self.assertIn("no-store",response["Cache-Control"])

    def test_specialist_cannot_access_customer_fragment(self):
        self.client.force_login(self.specialist)
        self.assertEqual(self.client.get(reverse("dashboard:reception_customer_preview"),{"customer_q":"Shared QA"}).status_code,403)

    def test_checklist_validates_keys_and_persists(self):
        url = reverse("dashboard:reception_checklist")
        self.assertEqual(self.client.get(url).status_code,405)
        response = self.client.post(url,{"checked":["opening:staff","invalid:key"]})
        self.assertEqual(response.status_code,302)
        row = ReceptionDayChecklist.scoped(self.salon).get(user=self.user,day=timezone.localdate())
        self.assertEqual(row.checked,["opening:staff"])
        self.client.logout()
        self.client.force_login(self.user)
        self.client.post(url,{"checked":["closing:cash"]})
        row.refresh_from_db()
        self.assertEqual(row.checked,["closing:cash"])
        self.assertEqual(ReceptionDayChecklist.scoped(self.salon).count(),1)

    def test_foreign_task_cannot_be_completed(self):
        task = ReceptionTask.objects.create(salon=self.other,creator=self.peer,assignee=self.peer,title="Foreign QA task",due_on=timezone.localdate())
        response = self.client.post(reverse("dashboard:reception_operations"),{"action":"complete","item_id":task.pk})
        self.assertEqual(response.status_code,404)
        task.refresh_from_db()
        self.assertIsNone(task.completed_at)

    def test_only_recipient_can_acknowledge(self):
        handover = ReceptionHandover.objects.create(salon=self.other,sender=self.peer,recipient=self.peer,day=timezone.localdate(),note="Foreign QA handover")
        response = self.client.post(reverse("dashboard:reception_operations"),{"action":"receive","item_id":handover.pk})
        self.assertEqual(response.status_code,404)
        handover.refresh_from_db()
        self.assertIsNone(handover.received_at)
