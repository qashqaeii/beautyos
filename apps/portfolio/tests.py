"""Regression checks for BeautyOS portfolio multi-upload and public folders."""
from io import BytesIO
from types import SimpleNamespace

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from PIL import Image

from apps.portfolio.forms import MultipleImageField, MultipleImageInput
from apps.portfolio.images import optimize_portfolio_image, MAX_SIDE
from apps.salons.views_public import build_portfolio_folders


def sample_image(name="sample.png"):
    stream = BytesIO()
    Image.new("RGB", (24, 24), "white").save(stream, format="PNG")
    return SimpleUploadedFile(name, stream.getvalue(), content_type="image/png")


class MultipleUploadTests(SimpleTestCase):
    def test_widget_allows_multiple_selection(self):
        widget = MultipleImageInput()
        self.assertTrue(widget.allow_multiple_selected)
        self.assertIn("multiple", widget.attrs)

    def test_accepts_multiple_images(self):
        images = MultipleImageField(required=False).clean([sample_image("one.png"), sample_image("two.png")])
        self.assertEqual(len(images), 2)

    def test_rejects_more_than_twelve_images(self):
        from django import forms
        with self.assertRaises(forms.ValidationError):
            MultipleImageField(required=False).clean([sample_image(str(i) + ".png") for i in range(13)])

    def test_empty_selection_is_valid(self):
        self.assertEqual(MultipleImageField(required=False).clean(None), [])


class PortfolioFolderTests(SimpleTestCase):
    def test_selected_cover_wins_and_services_are_separate(self):
        service_a = SimpleNamespace(name="مو")
        service_b = SimpleNamespace(name="ناخن")
        items = [
            SimpleNamespace(service_id=1, service=service_a, category="", is_folder_cover=False),
            SimpleNamespace(service_id=1, service=service_a, category="", is_folder_cover=True),
            SimpleNamespace(service_id=2, service=service_b, category="", is_folder_cover=False),
        ]
        folders = build_portfolio_folders(items)
        self.assertEqual(len(folders), 2)
        self.assertIs(folders[0]["cover"], items[1])
        self.assertEqual(folders[0]["title"], "مو")
        self.assertEqual(len(folders[0]["items"]), 2)
        self.assertEqual(folders[1]["title"], "ناخن")

    def test_uncategorized_items_share_fallback_folder(self):
        items = [SimpleNamespace(service_id=None, service=None, category="", is_folder_cover=False)]
        folders = build_portfolio_folders(items)
        self.assertEqual(folders[0]["title"], "سایر نمونه‌کارها")
        self.assertIs(folders[0]["cover"], items[0])


class PortfolioImageOptimizationTests(SimpleTestCase):
    def test_png_becomes_webp_without_mutating_source(self):
        source = sample_image()
        original = source.read()
        output = optimize_portfolio_image(source)
        self.assertTrue(output.name.endswith(".webp"))
        self.assertEqual(output.content_type, "image/webp")
        self.assertEqual(source.read(), original)
        with Image.open(output) as optimized:
            self.assertEqual(optimized.format, "WEBP")
            self.assertEqual(optimized.size, (24, 24))

    def test_large_image_is_resized(self):
        stream = BytesIO()
        Image.new("RGB", (2200, 500), "white").save(stream, format="JPEG")
        source = SimpleUploadedFile("wide.jpg", stream.getvalue(), content_type="image/jpeg")
        output = optimize_portfolio_image(source)
        with Image.open(output) as optimized:
            self.assertLessEqual(max(optimized.size), MAX_SIDE)

    def test_rejects_invalid_image(self):
        source = SimpleUploadedFile("bad.png", b"not an image", content_type="image/png")
        with self.assertRaises(ValueError):
            optimize_portfolio_image(source)

    def test_public_services_without_photos_get_empty_folders(self):
        services = [SimpleNamespace(pk=7, name="میکاپ"), SimpleNamespace(pk=8, name="پاکسازی پوست")]
        folders = build_portfolio_folders([], services=services)
        self.assertEqual([folder["title"] for folder in folders], ["میکاپ", "پاکسازی پوست"])
        self.assertTrue(all(folder["cover"] is None and folder["items"] == [] for folder in folders))

    def test_existing_service_folder_is_not_duplicated(self):
        service = SimpleNamespace(pk=7, name="میکاپ")
        item = SimpleNamespace(service_id=7, service=service, category="", is_folder_cover=False)
        folders = build_portfolio_folders([item], services=[service])
        self.assertEqual(len(folders), 1)
        self.assertIs(folders[0]["cover"], item)
