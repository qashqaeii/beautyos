"""Read-only Google reports. Store site totals independently of page rows."""
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import quote
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from apps.platform_admin.models import SEOReportRow, SEOSearchQuery

TOTAL = "@site-total"
SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly",
          "https://www.googleapis.com/auth/analytics.readonly"]
EVIDENCE = "Google API · automatic"

def property_for(source):
    return getattr(settings, "BEAUTYOS_GSC_PROPERTY" if source == "gsc" else "BEAUTYOS_GA4_PROPERTY", "").strip()

def configured(source):
    return bool(settings.BEAUTYOS_GOOGLE_CREDENTIALS and property_for(source))

def session():
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    credentials = service_account.Credentials.from_service_account_file(
        settings.BEAUTYOS_GOOGLE_CREDENTIALS, scopes=SCOPES)
    return AuthorizedSession(credentials)

def post(client, url, body):
    response = client.post(url, json=body, timeout=45)
    response.raise_for_status()
    return response.json()

def gsc_rows(client, prop, day, dimension=None):
    url = "https://www.googleapis.com/webmasters/v3/sites/" + quote(prop, safe="") + "/searchAnalytics/query"
    body = {"startDate": day.isoformat(), "endDate": day.isoformat(),
            "dimensions": ["date"] + ([dimension] if dimension else []),
            "type": "web", "dataState": "final", "rowLimit": 25000,
            "aggregationType": "byPage" if dimension == "page" else "byProperty"}
    for offset in range(0, 50000, 25000):
        rows = post(client, url, dict(body, startRow=offset)).get("rows", [])
        for row in rows:
            keys = row["keys"]
            if keys[0] != day.isoformat():
                raise ValueError("Unexpected Google report date")
            path = keys[1] if dimension else TOTAL
            if len(path) > 500:
                continue
            yield path, dict(visits=int(row["clicks"]), impressions=int(row["impressions"]),
                position=Decimal(str(row["position"])).quantize(Decimal("0.001")) if row["impressions"] else None,
                conversions=None, evidence=EVIDENCE)
        if len(rows) < 25000 or not dimension:
            break

def ga_rows(client, prop, day, pages=False):
    if not prop.isascii() or not prop.isdigit():
        raise ValueError("GA4 property must be numeric")
    url = f"https://analyticsdata.googleapis.com/v1beta/properties/{prop}:runReport"
    body = {"dateRanges": [{"startDate": day.isoformat(), "endDate": day.isoformat()}],
            "dimensions": [{"name":"landingPage"}] if pages else [],
            "metrics": [{"name":"sessions"}, {"name":"keyEvents"}],
            "limit": "10000"}
    for offset in range(0, 50000, 10000):
        result = post(client, url, dict(body, offset=str(offset)))
        rows = result.get("rows", [])
        for row in rows:
            path = row["dimensionValues"][0]["value"] if pages else TOTAL
            if len(path) > 500 or not path:
                continue
            visits, events = [Decimal(m["value"]) for m in row["metricValues"]]
            # GA4 key events may be fractional; the legacy model only supports integers.
            yield path, dict(visits=int(visits), impressions=None, position=None,
                conversions=int(events) if events == events.to_integral_value() else None,
                evidence=EVIDENCE)
        if not pages or offset + len(rows) >= int(result.get("rowCount",0)) or not rows:
            break

def sync_day(client, source, day):
    prop = property_for(source)
    queries = []
    if source == "gsc":
        rows = list(gsc_rows(client, prop, day))
        if rows:
            rows += list(gsc_rows(client, prop, day, "page"))
            queries = list(gsc_rows(client, prop, day, "query"))
    elif source == "ga4":
        rows = list(ga_rows(client, prop, day))
        if rows:
            rows += list(ga_rows(client, prop, day, True))
    else:
        raise ValueError("Unknown report source")
    # No rows is not proof of zero traffic. Preserve previously imported data.
    with transaction.atomic():
        for path, values in rows:
            SEOReportRow.objects.update_or_create(source=source, property_key=prop,
                day=day, path=path, defaults=values)
        if source == 'gsc' and rows:
            SEOSearchQuery.objects.filter(property_key=prop, day=day).delete()
            SEOSearchQuery.objects.bulk_create([SEOSearchQuery(property_key=prop, day=day, phrase=phrase, clicks=data['visits'], impressions=data['impressions'], position=data['position']) for phrase, data in queries])
    return len(rows) + len(queries)

def sync(source, days=7, client=None):
    if not configured(source):
        raise ValueError("Google reporting is not configured")
    if not 1 <= days <= 90:
        raise ValueError("days must be between 1 and 90")
    own = client is None
    client = client or session()
    try:
        # Allow for Google reporting lag; re-read overlapping days each run.
        end = timezone.localdate() - timedelta(days=3)
        return sum(sync_day(client, source, end-timedelta(days=i)) for i in range(days))
    finally:
        if own:
            client.close()

def status(source):
    prop = property_for(source)
    latest = SEOReportRow.objects.filter(source=source, property_key=prop,
        evidence=EVIDENCE).order_by("-updated_at").first() if prop else None
    return {"configured": configured(source), "property": prop,
            "last_import": latest.updated_at if latest else None}
