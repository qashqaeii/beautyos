"""Regression guards for the Neutral Minimal stylesheet integration.

These checks intentionally require no database or browser; full rendering remains
covered by the existing Django and browser suites.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "templates/base.html"
APP = ROOT / "templates/layouts/app_shell.html"
PUBLIC = ROOT / "templates/layouts/public_site.html"
SALON = ROOT / "templates/public/themes/salon_editorial.html"

WORKSPACE_STYLES = (
    "neutral-minimal-workspace.css",
    "neutral-minimal-dialogs.css",
    "neutral-minimal-finance.css",
    "neutral-minimal-directories.css",
)


def _source(path):
    return path.read_text(encoding="utf-8")


def test_final_visual_override_hook_is_last_in_head():
    base = _source(BASE)
    hook = "{% block final_visual_overrides %}{% endblock %}"
    assert base.count(hook) == 1
    head = base.split("</head>", 1)[0]
    assert head.rfind(hook) > head.rfind('<link')
    assert head.rfind(hook) > head.rfind('<script')


def test_workspace_styles_are_loaded_once_in_final_override():
    app = _source(APP)
    assert "{% block final_visual_overrides %}" in app
    assert "{% block shared_visual_styles %}" not in app
    for name in WORKSPACE_STYLES:
        assert app.count(name) == 1
        assert (ROOT / "static/css" / name).is_file()


def test_public_and_salon_neutral_styles_are_loaded_late():
    for template, filename in (
        (PUBLIC, "neutral-minimal-public.css"),
        (SALON, "neutral-minimal-salon.css"),
    ):
        source = _source(template)
        override = source.split("{% block final_visual_overrides %}", 1)[1].split(
            "{% endblock %}", 1
        )[0]
        assert filename in override
        assert source.count(filename) == 1
        assert (ROOT / "static/css" / filename).is_file()


def test_public_editorial_foundation_is_preserved():
    source = _source(PUBLIC)
    shared = source.split("{% block shared_visual_styles %}", 1)[1].split(
        "{% endblock %}", 1
    )[0]
    assert "public-shell-editorial.css" in shared
    assert "inside-editorial.css" in shared
