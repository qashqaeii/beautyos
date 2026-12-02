from django.core.management.base import BaseCommand, CommandError
from apps.platform_admin.operations_center import health_snapshot
from apps.platform_admin.models import OperationsRecord


class Command(BaseCommand):
    help="Run read-only checks; record a redacted failure report only with --record."
    def add_arguments(self,parser):
        parser.add_argument("--record",action="store_true")
    def handle(self,*args,**options):
        rows=health_snapshot()["checks"]
        for row in rows:
            self.stdout.write(f'{row["state"]}: {row["label"]}')
        findings=[row for row in rows if row["state"] in ("failed","warn","unknown")]
        if findings and options["record"]:
            try:
                OperationsRecord.objects.create(kind="health",title="بررسی سلامت نیازمند پیگیری",severity="high",evidence="; ".join(row["label"]+": "+row["state"] for row in findings))
            except Exception:
                raise CommandError("Health findings could not be persisted; inspect service logs.") from None
        if findings:
            raise CommandError("Health checks need attention.")
