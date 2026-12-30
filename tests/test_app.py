"""Smoke test of the Streamlit page: fill in the form, press the button, check the sections.
No API key is used, so the summary section only shows its hint."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")  # load_dotenv does not override an existing variable
    return AppTest.from_file(APP, default_timeout=180)


def submit(app, title, part_id=""):
    app.run()
    app.text_input[0].input(title)
    if part_id:
        part_box = app.selectbox[0]
        part_box.select(next(label for label in part_box.options if label.startswith(part_id)))
    app.button[0].click()
    app.run()
    assert not app.exception
    return app


def test_page_shows_matches_and_impact(app):
    submit(app, "Bracket cracks under vibration", "PRT-1044")
    text = " ".join(m.value for m in app.markdown)
    assert text.count("**CR-") == 5
    assert "Products (3)" in text
    assert app.warning  # the BOM loop warning
    assert any("ANTHROPIC_API_KEY" in i.value for i in app.info)


def test_page_without_part_says_impact_unknown(app):
    submit(app, "Bracket cracks under vibration")
    assert any("impact is unknown" in i.value for i in app.info)


def test_part_list_is_searchable_by_name(app):
    app.run()
    assert "PRT-1072 · Pump Casing HS-001" in app.selectbox[0].options
