from pathlib import Path

from django.conf import settings
from PIL import Image


def test_specialist_editorial_assets_are_valid_and_lightweight():
    root = Path(settings.BASE_DIR) / "static"
    names = ("workspace", "calendar", "appointments", "customers", "services", "requests", "hours", "tasks", "finance")
    css = (root / "css" / "specialist-editorial-headers.css").read_text(encoding="utf-8")
    for name in names:
        path = root / "images" / "specialist-editorial" / f"{name}.webp"
        assert path.stat().st_size < 40000
        with Image.open(path) as image:
            assert image.format == "WEBP"
            assert image.size == (660, 210)
            image.verify()
        assert f'specialist-editorial="{name}"' in css
        assert f'specialist-editorial/{name}.webp' in css
