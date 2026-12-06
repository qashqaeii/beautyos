"""Read-only action center built on existing customer health and task services."""
from datetime import timedelta
from apps.salons.models import SalonMembership
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.customer_success import health_snapshot
from apps.platform_admin.followups import followup_queue
from apps.platform_admin.models import CustomerSuccessTask, PlatformActivityEvent, CustomerFeedback

def workspace_context(*, now=None):
    now = now or timezone.now()
    rows = health_snapshot(now=now)
    by_id = {r["salon"].pk:r for r in rows}
    active = [r for r in rows if r["salon"].is_active]
    queue = followup_queue(now=now, limit=len(rows))
    items = [i for i in queue["items"] if i["salon"].is_active]
    tasks = CustomerSuccessTask.objects.filter(completed_at__isnull=True)
    open_tasks = list(tasks.select_related("owner").order_by("due_at","pk"))
    task_map = {}
    for task in open_tasks:
        task_map.setdefault(task.salon_id, task)
    def url(route, suffix=""):
        return reverse("platform_admin:"+route)+suffix
    owners = {}
    for membership in SalonMembership.objects.filter(salon_id__in=[i["salon"].pk for i in items], role=SalonMembership.Role.OWNER, is_active=True).select_related("user").order_by("pk"):
        owners.setdefault(membership.salon_id, membership.user.full_name)
    for item in items:
        salon = item["salon"]
        item["owner_name"] = owners.get(salon.pk, "")
        item["last"] = by_id[salon.pk]["last"]
        item["task"] = task_map.get(salon.pk)
        reasons = item["reasons"]
        kind = "support" if "پشتیبانی باز" in reasons else "renewal" if "پایان تاریخ اشتراک" in reasons else "recovery" if "افت فعالیت ثبت‌شده" in reasons else "onboarding"
        item["task_url"] = url("success_tasks", f"?salon={salon.pk}&kind={kind}&new=1" if not item["task"] else f"?salon={salon.pk}")
    setup = sum(not r["setup"] for r in active)
    expiring = sum(r["expiring"] for r in active)
    recent = PlatformActivityEvent.objects.filter(occurred_at__gte=now-timedelta(days=7), occurred_at__lt=now, salon__is_active=True).values("salon_id").distinct().count()
    recovery = sum(bool(r["previous"] and not r["recent"]) for r in active)
    complaints = CustomerFeedback.objects.filter(kind="complaint", salon__is_active=True).exclude(status="closed").count()
    health = [{"label":label,"count":sum(r["segment"]==key for r in rows),"key":key,"url":url("customer_success","?segment="+key)} for key,label in (("active","فعال مشاهده‌شده"),("attention","نیازمند توجه"),("unknown","داده فعالیت ناکافی"),("disabled","غیرفعال اداری"))]
    offset = 0
    for h in health:
        h["share"] = round(h["count"]*100/len(rows),1) if rows else 0
        h["arc"] = h["count"]*100/len(rows) if rows else 0
        h["offset"] = -offset
        offset += h["arc"]
    kpis = [
        ("کل سالن‌ها",len(rows),"store",url("salons")),
        ("راه‌اندازی ناتمام",setup,"rocket",url("salons","?status=setup")),
        ("دارای رویداد در ۷ روز",recent,"activity",url("customer_success","?activity=7")),
        ("نیازمند پیگیری",len(items),"heart-pulse","#cs-queue"),
        ("انقضا تا ۷ روز",expiring,"calendar-clock",url("subscriptions","?tab=renewals")),
        ("پیگیری باز",len(open_tasks),"clipboard-list",url("success_tasks")),
    ]
    actions = [
        ("تکمیل راه‌اندازی",setup,"rocket",url("salons","?status=setup")),
        ("بررسی تمدید اشتراک",expiring,"calendar-clock",url("subscriptions","?tab=renewals")),
        ("بررسی افت فعالیت ثبت‌شده",recovery,"activity",url("customer_success","?activity=drop#health-directory")),
        ("شکایات تعیین‌تکلیف‌نشده",complaints,"message-square",url("customer_feedback","?kind=complaint")),
        ("پیگیری‌های سررسیدشده",sum(t.due_at<=now for t in open_tasks),"clock",url("success_tasks","?status=overdue")),
    ]
    groups = [
        ("مدیریت مشتریان","users-round",[("مدیریت سالن‌ها","salons",""),("راه‌اندازی ناتمام","salons","?status=setup")]),
        ("سلامت و استفاده","heart-pulse",[("سلامت و نگهداشت مشتریان","customer_success","#health-directory")]),
        ("نگهداشت و بازگشت","refresh-cw",[("نگهداشت و ریزش","customer_success","#retention"),("بازیابی مشتری","success_tasks","?kind=recovery")]),
        ("صدای مشتری","messages-square",[("رضایت و بازخورد مشتریان","customer_feedback","")]),
    ]
    return {"kpis":kpis,"action_rows":[a for a in actions if a[1]],"health_total":len(rows),"health":health,"queue_items":items[:12],"queue_total":len(items),
            "groups":[(label,icon,[(name,url(route,suffix)) for name,route,suffix in links]) for label,icon,links in groups]}
