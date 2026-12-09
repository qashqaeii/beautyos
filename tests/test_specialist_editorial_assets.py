from pathlib import Path

from django.conf import settings
from PIL import Image


def test_specialist_editorial_assets_are_valid_and_lightweight():
    root = Path(settings.BASE_DIR) / "static"
    names = {"calendar": "calendar", "appointments": "appointments",
             "customers": "customers", "services": "services", "requests": "requests",
             "hours": "working-hours", "tasks": "tasks", "finance": "finance"}
    css = (root / "css" / "specialist-editorial-headers.css").read_text(encoding="utf-8")
    # The current design uses shared HEADER assets; workspace deliberately has no illustration.
    for section, filename in names.items():
        path = root / "images" / "HEADER" / f"{filename}.webp"
        assert path.stat().st_size < 250_000
        with Image.open(path) as image:
            assert image.format == "WEBP"
            assert image.width > 0 and image.height > 0
            image.verify()
        assert f'specialist-editorial="{section}"' in css
        assert f'HEADER/{filename}.webp' in css
    assert 'specialist-editorial="workspace"] .sp-editorial-art{display:none!important;}' in css
