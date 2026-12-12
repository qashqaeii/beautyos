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
    assert "min-height:124px" in css
    assert "min-height:44px" in css
    assert "sp-header-icon" in (root / "templates/layouts/app_shell.html").read_text(encoding="utf-8")
    assert "grid-column:1/-1;grid-row:2" in css
    assert "grid-column:2;grid-row:1" in css
    assert "minmax(0,34%) minmax(0,25%)" in css
    assert "--sp-art-scale:1.99" in css
    assert "--sp-art-scale:1.25" in css
    assert "background-size:auto calc(var(--sp-art-height)" in css
    assert "../images/specialist-editorial/workspace.webp" not in css
    assert '[data-specialist-editorial="workspace"] .sp-editorial-art{display:none!important;}' in css
    assert "request.resolver_match.url_name != 'specialist_workspace'" in (root / "templates/layouts/app_shell.html").read_text(encoding="utf-8")
    assert "maison-unified-header:not(:has" not in css
    assert "background:var(--sp-editorial-art) center/contain" in css
    assert "100% 100%" not in css
    # The decorative illustration must not be cropped; the separate hero
    # background is intentionally allowed to cover the header surface.
    import re
    art_rules = re.findall(r"([^{}]*\\.sp-editorial-art[^{}]*)\\{([^{}]*)\\}", css)
    assert art_rules
    for selector, declarations in art_rules:
        assert not re.search(r"background-size\\s*:\\s*cover\\b", declarations), selector
        assert not re.search(r"background\\s*:[^;]*?/\\s*cover\\b", declarations), selector
    assert "rose-gold flourish" in css
    assert "<svg" in (root / "templates/appointments/partials/calendar_day_header.html").read_text(encoding="utf-8")

def test_specialist_layered_header_assets_exist():
    root = Path(settings.BASE_DIR)
    assets = root / "static/images/HEADER"
    css = (root / "static/css/specialist-editorial-headers.css").read_text(encoding="utf-8")
    for name in ("header-background", "header-wave", "calendar", "appointments", "customers", "services", "working-hours", "tasks", "requests", "finance"):
        asset = assets / (name + ".webp")
        assert asset.is_file(), str(asset)
        with asset.open("rb") as stream:
            signature = stream.read(12)
        assert signature[:4] == b"RIFF" and signature[8:12] == b"WEBP", str(asset)
        assert f"../images/HEADER/{name}.webp" in css
    assert "center/contain no-repeat" in css
    assert "pointer-events:none" in css
