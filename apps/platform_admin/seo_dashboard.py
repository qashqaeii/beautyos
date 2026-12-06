"""Search performance only: never sum page/query rows into site totals."""
from datetime import timedelta
from collections import defaultdict
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.google_reporting import TOTAL, property_for, status, EVIDENCE
from apps.platform_admin.models import SEOReportRow, SEOSearchQuery, TechnicalSEOScan
from apps.platform_admin.technical_seo import origin
from apps.platform_admin.seo_workspace import ISSUES, audit_queryset


def metrics(rows):
    if not rows:
        return (None, None, None, None)
    clicks = sum(r.visits for r in rows)
    impressions = sum(r.impressions for r in rows) if all(r.impressions is not None for r in rows) else None
    ctr = round(100 * clicks / impressions, 2) if impressions else None
    position = round(sum((r.position or 0) * r.impressions for r in rows) / impressions, 2) if impressions and all(r.position is not None or not r.impressions for r in rows) else None
    return clicks, impressions, ctr, position


def ranked(rows, name, clicks):
    groups = defaultdict(list)
    for row in rows:
        groups[getattr(row, name)].append(row)
    result = []
    for label, items in groups.items():
        c = sum(getattr(row, clicks) for row in items)
        i = sum(row.impressions for row in items) if all(row.impressions is not None for row in items) else None
        p = round(sum((row.position or 0)*row.impressions for row in items)/i, 2) if i and all(row.position is not None or not row.impressions for row in items) else None
        result.append({"label":label, "clicks":c, "impressions":i, "position":p, "ctr":round(c*100/i,2) if i else None})
    return sorted(result, key=lambda r:(-r["clicks"], r["label"]))


def dashboard_context(params):
    days = int(params.get("days")) if params.get("days") in ("7","30","90") else 30
    end = timezone.localdate()-timedelta(days=3)
    start = end-timedelta(days=days-1)
    metric = params.get("metric", "clicks")
    keys = ("clicks","impressions","ctr","position")
    if metric not in keys:
        metric = "clicks"
    prop = property_for("gsc")
    qs = SEOReportRow.objects.filter(source="gsc",property_key=prop,evidence=EVIDENCE) if prop else SEOReportRow.objects.none()
    totals = qs.filter(path=TOTAL)
    current = list(totals.filter(day__range=(start,end)).order_by("day"))
    previous = list(totals.filter(day__range=(start-timedelta(days=days),start-timedelta(days=1))))
    values = metrics(current)
    previous_values = metrics(previous)
    comparable = len(current)==len(previous)==days
    links = lambda name: reverse("platform_admin:"+name)
    gsc = reverse("platform_admin:seo_metrics",args=["gsc"])
    tech = links("seo_technical")
    try:
        scan = TechnicalSEOScan.objects.filter(origin=origin()).first()
    except ValueError:
        scan = None
    rows = scan.results if scan else []
    inspected = [r for r in rows if (r.get("index") or {}).get("verdict")]
    score = round(100*sum(not r["issues"] for r in rows)/len(rows)) if rows else None
    indexed = sum(r["index"]["verdict"]=="PASS" for r in inspected) if inspected else None
    labels = ("کلیک ارگانیک","نمایش گوگل","نرخ کلیک ٪","میانگین رتبه")
    icons = ("mouse-pointer-click","eye","percent","chart-line")
    cards = [(label,value,icon,gsc,("دوره قبل: "+str(old)) if comparable and old is not None else "پوشش گزارش: %s از %s روز"%(len(current),days)) for label,value,icon,old in zip(labels,values,icons,previous_values)]
    cards += [("سلامت فنی نمونه",score,"shield-check",tech,"درصد مسیرهای بدون هشدار"),("ایندکس تأییدشده",indexed,"file-check",tech,"از %s URL بررسی‌شده"%len(inspected))]
    k = keys.index(metric)
    points = [(r.day, metrics([r])[k]) for r in current]
    points = [(d,float(value)) for d,value in points if value is not None]
    maximum = max((value for _,value in points),default=0) or 1
    chart, lines = [], []
    for day,value in points:
        point = {"day":day,"value":round(value,2),"x":round(32+(day-start).days*656/max(days-1,1),2),"y":round(16+(value/maximum if metric=="position" else 1-value/maximum)*144,2)}
        if chart and day-chart[-1]["day"]==timedelta(days=1):
            lines.append((chart[-1],point))
        chart.append(point)
    pages = ranked(qs.filter(day__range=(start,end)).exclude(path=TOTAL),"path","visits")
    queries = ranked(SEOSearchQuery.objects.filter(property_key=prop,day__range=(start,end)) if prop else SEOSearchQuery.objects.none(),"phrase","clicks")
    opportunities = sorted([row for row in queries if row["position"] is not None and 4<=row["position"]<=20 and (row["impressions"] or 0)>=100],key=lambda r:-r["impressions"])[:5]
    actions = [(label,audit_queryset().filter(rule).count(),links("seo_audit")+"?issue="+key) for key,(label,rule) in ISSUES.items()]
    actions += [("مسیرهای دارای هشدار فنی",sum(bool(r["issues"]) for r in rows),tech),("URLهای بررسی‌شده بدون تأیید ایندکس",sum(r["index"]["verdict"]!="PASS" for r in inspected),tech)]
    return {"days":days,"periods":(7,30,90),"metric":metric,"metric_options":zip(keys,labels),"start":start,"end":end,"coverage":len(current),"cards":cards,"chart":chart,"lines":lines,"maximum":round(maximum,2),"pages":pages[:5],"queries":queries[:5],"opportunities":opportunities,"actions":[a for a in actions if a[1]],"gsc":status("gsc"),"ga4":status("ga4"),"scan":scan,"comparable":comparable}
