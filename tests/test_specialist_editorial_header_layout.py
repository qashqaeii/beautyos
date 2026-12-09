from pathlib import Path
from django.conf import settings

def test_specialist_editorial_has_independent_art_region():
    root = Path(settings.BASE_DIR)
    for name in ("layouts/app_shell.html", "appointments/partials/calendar_day_header.html"):
        source = (root / "templates" / name).read_text(encoding="utf-8")
        assert 'class="sp-editorial-art" aria-hidden="true"' in source
    css = (root / "static/css/specialist-editorial-headers.css").read_text(encoding="utf-8")
    assert "grid-column:2;grid-row:1" in css
    assert "grid-column:3;grid-row:1" in css
    assert "radial-gradient" in css

    assert ".sp-editorial-art::before" in css
    assert ":has(.maison-page-actions:empty)" in css
    assert "background-size:cover" in css
