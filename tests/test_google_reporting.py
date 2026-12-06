from datetime import date
from unittest.mock import Mock
import pytest
from apps.platform_admin.google_reporting import sync_day, TOTAL
from apps.platform_admin.models import SEOReportRow

@pytest.mark.django_db
def test_gsc_sync_idempotent(settings):
    settings.BEAUTYOS_GSC_PROPERTY = "sc-domain:example.com"
    client = Mock()
    day = date(2025, 1, 1)
    def response(url, json, timeout):
        keys = [day.isoformat()]
        if "page" in json["dimensions"]:
            keys.append("https://example.com/")
        if "query" in json["dimensions"]:
            keys.append("beautyos")
        result = Mock()
        result.json.return_value = {"rows":[{"keys":keys,"clicks":4,"impressions":20,"position":5}]}
        return result
    client.post.side_effect = response
    assert sync_day(client, "gsc", day) == 3
    assert sync_day(client, "gsc", day) == 3
    assert SEOReportRow.objects.count() == 2
    assert SEOReportRow.objects.get(path=TOTAL).visits == 4
    from apps.platform_admin.models import SEOSearchQuery
    assert SEOSearchQuery.objects.get().phrase == "beautyos"

@pytest.mark.django_db
def test_missing_gsc_rows_are_not_zero(settings):
    settings.BEAUTYOS_GSC_PROPERTY = "sc-domain:example.com"
    client = Mock()
    client.post.return_value.json.return_value = {}
    assert sync_day(client, "gsc", date(2025,1,1)) == 0
    assert not SEOReportRow.objects.exists()
