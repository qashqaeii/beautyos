from collections import Counter
import json
from uuid import UUID
from django.core.management.base import CommandError
from django.core.management.base import BaseCommand
from django.utils import timezone
from apps.platform_admin.models import SalonSubscription
from apps.platform_admin.credit_reconciliation import reconcile_credit

class Command(BaseCommand):
    help = "Read-only audit of Solo paid-period evidence. Never creates credit."
    def add_arguments(self, parser):
        parser.add_argument("--salon-id",type=UUID)
    def handle(self,*args,**options):
        qs=SalonSubscription.objects.filter(plan__product_tier="solo").select_related("plan").order_by("pk")
        if options["salon_id"] is not None:
            qs=qs.filter(salon_id=options["salon_id"])
        counts=Counter()
        now=timezone.now()
        for sub in qs.iterator(chunk_size=100):
            row=reconcile_credit(sub,now=now)
            counts[row["status"]]+=1
            self.stdout.write(json.dumps({"subscription_id":sub.pk,"salon_id":str(sub.salon_id),
                **{k:v for k,v in row.items() if k!="periods"}},ensure_ascii=False))
        self.stdout.write(json.dumps({"summary":dict(counts),"read_only":True}))
