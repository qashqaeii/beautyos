from django.core.management.base import BaseCommand
from apps.platform_admin.models import PlatformWorkflow
from apps.platform_admin.platform_workflows import run_workflow


class Command(BaseCommand):
    help = "Preview active platform workflows; --apply explicitly creates internal tasks."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        for pk in PlatformWorkflow.objects.filter(is_active=True).values_list("pk",flat=True):
            result = run_workflow(pk, apply=options["apply"])
            self.stdout.write(f"workflow={pk} {result}")
