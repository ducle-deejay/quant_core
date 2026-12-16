import importlib.util
from pathlib import Path

import pytest


APP_SCRIPTS = sorted((Path(__file__).resolve().parents[1] / "apps" / "data").glob("*.py"))


@pytest.mark.parametrize("script", APP_SCRIPTS, ids=lambda path: path.name)
def test_app_script_imports(script: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATA_ROOT", str(tmp_path))
    spec = importlib.util.spec_from_file_location(f"app_{script.stem}", script)
    assert spec is not None and spec.loader is not None
    spec.loader.exec_module(importlib.util.module_from_spec(spec))
