"""Guard against mixing the independent cash ledger with salon commissions."""
from django.template.loader import get_template
from django.test import SimpleTestCase


class SpecialistFinanceTemplateIsolationTests(SimpleTestCase):
    def test_personal_finance_uses_independent_layout(self):
        template = get_template("dashboard/specialist_personal_finance.html")
        source = template.template.source
        self.assertIn("{% extends specialist_layout %}", source)
        self.assertIn("{{ booked|fa_money }}", source)
        self.assertIn("{{ received|fa_money }}", source)

    def test_salon_commission_ledger_keeps_its_own_template(self):
        template = get_template("dashboard/specialist_finance.html")
        source = template.template.source
        self.assertIn("layouts/app_shell.html", source)
        self.assertIn("پورسانت", source)
        self.assertNotIn("{% extends specialist_layout %}", source)
