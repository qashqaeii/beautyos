from django.core.management.base import BaseCommand, CommandError
from apps.platform_admin.technical_seo import run_scan

class Command(BaseCommand):
    help = "Audit configured public site; no redirects or arbitrary link crawling."
    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=30)
        parser.add_argument("--inspect-limit", type=int, default=0)
    def handle(self, *args, **options):
        try:
            scan = run_scan(options["limit"], options["inspect_limit"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Scan {scan.pk}: {scan.coverage} paths")
