from pathlib import Path
from django.conf import settings

def test_specialist_editorial_art_is_decorative_and_actions_remain_live():
    root = Path(settings.BASE_DIR)
    for name in ("layouts/app_shell.html", "appointments/partials/calendar_day_header.html"):
        source = (root / "templates" / name).read_text(encoding="utf-8")
        assert 'class="sp-editorial-art" aria-hidden="true"' in source
    css = (root / "static/css/specialist-editorial-headers.css").read_text(encoding="utf-8")
    assert "pointer-events:none" in css
    assert "grid-column:1;grid-row:1" in css
    assert "grid-column:3;grid-row:1" in css
    assert "min-height:104px" in css
    assert "min-height:44px" in css
    assert "sp-header-icon" in (root / "templates/layouts/app_shell.html").read_text(encoding="utf-8")
    assert "grid-column:1/-1;grid-row:2" in css
    assert "mask-image:linear-gradient" in css
    assert "grid-column:2;grid-row:1" in css
    assert "aspect-ratio:22/7" in css
    assert "background:var(--sp-editorial-art) center/contain" in css
    assert "mask-composite:intersect" in css
    assert "100% 100%" not in css
    assert "background-size:cover" not in css
    assert "rose-gold flourish" in css
    assert "<svg" in (root / "templates/appointments/partials/calendar_day_header.html").read_text(encoding="utf-8")
