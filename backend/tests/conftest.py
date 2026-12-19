import pytest


@pytest.fixture(autouse=True)
def _figure_classifier_off(monkeypatch):
    """Tests run without the trained figure classifier unless a test switches it on itself,
    so existing material tests do not depend on what a shipped model predicts."""
    monkeypatch.setenv("BROFESSOR_FIGCLASS", "off")
