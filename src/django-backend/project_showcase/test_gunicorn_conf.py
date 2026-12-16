import runpy
from pathlib import Path

import pytest

GUNICORN_CONF = Path(__file__).resolve().parent.parent / "gunicorn.conf.py"


def on_starting():
    return runpy.run_path(str(GUNICORN_CONF))["on_starting"]


def test_production_refuses_to_start_without_kenni(monkeypatch) -> None:
    monkeypatch.delenv("KENNI_ISSUER", raising=False)

    with pytest.raises(SystemExit, match="KENNI_ISSUER"):
        on_starting()(server=None)


def test_production_starts_with_kenni_configured(monkeypatch) -> None:
    monkeypatch.setenv("KENNI_ISSUER", "https://idp.kenni.is/naglasupan.is")

    on_starting()(server=None)
