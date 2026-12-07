"""Read-only operational probes. Never expose secrets or mutate infrastructure."""
from pathlib import Path
from datetime import timedelta
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from apps.audit.models import AuditLog
from apps.platform_admin.models import OperationsRecord
from time import monotonic
import logging
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import connections
from django.db.migrations.executor import MigrationExecutor
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET
from apps.platform_admin.guards import platform_required

logger=logging.getLogger(__name__)


def health_snapshot():
    checks=[]
    connection=connections["default"]
    started=monotonic()
    db_ok=False
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            db_ok=cursor.fetchone()[0]==1
    except Exception:
        logger.warning("Platform operations database probe failed",exc_info=False)
    elapsed=round((monotonic()-started)*1000,1)
    checks.append({"label":"ارتباط پایگاه داده","state":"ok" if db_ok else "failed","detail":f"SELECT 1 · {elapsed} ms" if db_ok else "پاسخ معتبر دریافت نشد"})
    if db_ok:
        try:
            executor=MigrationExecutor(connection)
            pending=len(executor.migration_plan(executor.loader.graph.leaf_nodes()))
            checks.append({"label":"مایگریشن‌ها","state":"warn" if pending else "ok","detail":f"{pending} مایگریشن اجرا نشده"})
        except Exception:
            logger.warning("Platform operations migration probe failed",exc_info=False)
            checks.append({"label":"مایگریشن‌ها","state":"unknown","detail":"بررسی ناموفق"})
    else:
        checks.append({"label":"مایگریشن‌ها","state":"unknown","detail":"پایگاه داده در دسترس نیست"})
    static_root=getattr(settings,"STATIC_ROOT",None)
    present=bool(static_root and (Path(static_root)/"css"/"beautyos.css").is_file())
    checks.append({"label":"فایل‌های استاتیک جمع‌آوری‌شده","state":"ok" if present else "warn","detail":"فایل اصلی موجود است" if present else "وجود فایل تأیید نشد"})
    for label,value in (
        ("دیباگ غیرفعال",not settings.DEBUG),
        ("کوکی امن نشست",settings.SESSION_COOKIE_SECURE),
        ("کوکی امن CSRF",settings.CSRF_COOKIE_SECURE),
        ("هدایت HTTPS",settings.SECURE_SSL_REDIRECT),
    ):
        checks.append({"label":label,"state":"ok" if value else "warn","detail":"فعال" if value else "غیرفعال؛ محیط انتشار را بررسی کنید"})
    integrations=[
        {"label":"کلید پیامک کاوه‌نگار","configured":bool(getattr(settings,"BEAUTYOS_KAVENEGAR_API_KEY",""))},
        {"label":"پرچم ارسال خودکار موجود","configured":bool(getattr(settings,"BEAUTYOS_AUTOMATION_SEND_ENABLED",False))},
    ]
    return {"checks":checks,"integrations":integrations,"checked_at":timezone.now()}


@platform_required
@require_GET
def health(request):
    return render(request,"platform_admin/operations_health.html",health_snapshot())


@platform_required
@require_GET
def team(request):
    from urllib.parse import urlencode
    users = get_user_model().objects.filter(is_superuser=True)
    since = timezone.now() - timedelta(days=30)
    summary = users.aggregate(
        total=Count("pk"),
        active=Count("pk", filter=Q(is_active=True)),
        inactive=Count("pk", filter=Q(is_active=False)),
        recent_login=Count("pk", filter=Q(last_login__gte=since, last_login__lte=timezone.now())),
    )
    q = request.GET.get("q", "").strip()[:80]
    status = request.GET.get("status", "")
    status = status if status in ("active", "inactive") else ""
    if q:
        digits = q.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
        phone = digits[1:] if digits.startswith("09") else digits
        users = users.filter(Q(full_name__icontains=q) | Q(phone__icontains=phone))
    if status:
        users = users.filter(is_active=status == "active")
    page = Paginator(users.order_by("-is_active", "full_name", "pk"), 15).get_page(request.GET.get("page"))
    return render(request, "platform_admin/operations_team.html", {
        "page": page, "summary": summary, "q": q, "status": status,
        "total": summary["total"], "active": summary["active"],
        "page_query": urlencode({"q": q, "status": status}),
    })


def overview_context(days=30):
    data = health_snapshot()
    now = data["checked_at"]
    first = timezone.localdate(now) - timedelta(days=days-1)
    users = get_user_model().objects.all()
    records = OperationsRecord.objects.all()
    pending = records.filter(status="open")
    logs = AuditLog.objects.filter(created_at__date__gte=first, created_at__lte=now)
    security = logs.filter(action=AuditLog.Action.SECURITY)
    def daily(qs):
        return {row["day"]: row["total"] for row in qs.order_by().annotate(
            day=TruncDate("created_at", tzinfo=timezone.get_current_timezone())
        ).values("day").annotate(total=Count("pk"))}
    dates = [first + timedelta(days=i) for i in range(days)]
    all_daily, sec_daily = daily(logs), daily(security)
    all_counts = [all_daily.get(day, 0) for day in dates]
    sec_counts = [sec_daily.get(day, 0) for day in dates]
    maximum = max([1] + all_counts)
    def points(counts):
        return " ".join(f"{20+i*560/(days-1):.2f},{126-n*106/maximum:.2f}" for i,n in enumerate(counts))
    check_counts = {state: sum(row["state"] == state for row in data["checks"])
                    for state in ("ok", "warn", "failed", "unknown")}
    history = []
    for kind, label, icon in (
        ("backup", "آخرین سابقه پشتیبان‌گیری", "database-backup"),
        ("restore", "آخرین سابقه آزمون بازیابی", "rotate-ccw"),
        ("release", "آخرین سابقه انتشار", "package-check"),
        ("security", "آخرین سابقه بازبینی امنیت", "shield-check"),
    ):
        record = records.filter(kind=kind).first()
        history.append({"kind":kind,"label":label,"icon":icon,"record":record})
    return {**data, "days":days, "user_count":users.count(),
            "admin_count":users.filter(is_active=True,is_superuser=True).count(),
            "incident_count":pending.filter(kind="incident").count(),
            "open_count":pending.count(), "urgent_count":pending.filter(severity__in=["high","critical"]).count(),
            "config_count":pending.filter(kind="config").count(),
            "privacy_count":pending.filter(kind="privacy").count(),
            "check_counts":check_counts, "check_total":len(data["checks"]),
            "history":history, "audit_count":logs.count(),"security_count":security.count(),
            "chart_points":points(all_counts),"security_points":points(sec_counts),
            "chart_max":maximum,"chart_has_activity":any(all_counts),
            "chart_ticks":[dates[i] for i in (0,(days-1)//4,(days-1)//2,3*(days-1)//4,days-1)],
            "recent_records":list(pending.order_by("-created_at","-pk").values("pk","kind","title","severity","created_at")[:5])}
