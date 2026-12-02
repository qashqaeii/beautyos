"""Read-only operational probes. Never expose secrets or mutate infrastructure."""
from pathlib import Path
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
    users=get_user_model().objects.filter(is_superuser=True).order_by("-is_active","full_name","pk")
    return render(request,"platform_admin/operations_team.html",{"page":Paginator(users,25).get_page(request.GET.get("page")),
        "total":users.count(),"active":users.filter(is_active=True).count()})
