from django.core.management.base import BaseCommand, CommandError
from apps.platform_admin.google_reporting import configured, sync

class Command(BaseCommand):
    help = "Fetch read-only Google reports into BeautyOS (idempotent)."
    def add_arguments(self, parser):
        parser.add_argument("--source", choices=["gsc","ga4","all"], default="all")
        parser.add_argument("--days", type=int, default=7)
    def handle(self, *args, **options):
        sources = ["gsc","ga4"] if options["source"] == "all" else [options["source"]]
        failed = []
        for source in sources:
            if not configured(source):
                self.stdout.write(f"{source}: not configured")
                continue
            try:
                count = sync(source, options["days"])
                self.stdout.write(f"{source}: imported {count} rows")
            except Exception as exc:
                # Never print tokens, credential paths or raw Google error bodies.
                self.stderr.write(f"{source}: failed ({type(exc).__name__})")
                failed.append(source)
        if failed:
            raise CommandError("Google reporting failed: " + ", ".join(failed))
