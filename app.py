"""Desktop application entry point for PowerPlan Importer."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import webview

from powercfg_service import BALANCED_ALIAS, PowerCfgService

APP_TITLE = "PowerPlan Importer"
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
EXE_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
WEB_DIR = BUNDLE_DIR / "web"
DEFAULT_PLANS_DIR = (
    EXE_DIR / "Power Plans"
    if (EXE_DIR / "Power Plans").exists()
    else BUNDLE_DIR / "Power Plans"
)
APP_DATA_DIR = Path(os.environ.get("APPDATA", Path.home())) / "Powerplan-Importer"
SETTINGS_PATH = APP_DATA_DIR / "settings.json"


class SettingsStore:
    """Persists lightweight user settings as JSON."""

    def __init__(self, path: Path = SETTINGS_PATH) -> None:
        self.path = path
        self.data: dict[str, Any] = {
            "plans_dir": str(DEFAULT_PLANS_DIR),
            "activate_on_import": True,
        }
        self._load()

    def _load(self) -> None:
        try:
            if self.path.exists():
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self.data.update(loaded)
        except Exception:
            pass

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        except Exception:
            pass


class DesktopApi:
    """Bridge exposed to the WebView frontend via window.pywebview.api."""

    def __init__(self) -> None:
        self.service = PowerCfgService()
        self.settings = SettingsStore()
        self._window: webview.Window | None = None
        self._sys_info = self.service.get_system_info()

    def attach_window(self, window: webview.Window) -> None:
        self._window = window

    def _get_plans_dir(self) -> Path:
        raw = self.settings.data.get("plans_dir") or str(DEFAULT_PLANS_DIR)
        p = Path(raw)
        if not p.exists() and DEFAULT_PLANS_DIR.exists():
            return DEFAULT_PLANS_DIR
        return p

    def get_initial_state(self) -> dict[str, Any]:
        plans_dir = self._get_plans_dir()
        library = self.service.scan_pow_library(plans_dir, self._sys_info)
        schemes_res = self.service.list_schemes()
        return {
            "system": self._sys_info,
            "settings": dict(self.settings.data),
            "plans_dir": str(plans_dir),
            "default_plans_dir": str(DEFAULT_PLANS_DIR),
            "library": library,
            "schemes_result": schemes_res.to_dict(),
        }

    def refresh_all(self) -> dict[str, Any]:
        self._sys_info = self.service.get_system_info()
        return self.get_initial_state()

    def import_pow(self, path: str, activate: bool = False) -> dict[str, Any]:
        return self.service.import_pow(path, activate=activate).to_dict()

    def activate_scheme(self, guid_or_alias: str) -> dict[str, Any]:
        return self.service.set_active(guid_or_alias).to_dict()

    def reset_to_balanced(self) -> dict[str, Any]:
        return self.service.set_active(BALANCED_ALIAS).to_dict()

    def activate_builtin_preset(self, preset: str) -> dict[str, Any]:
        if preset == "balanced":
            return self.service.set_active(BALANCED_ALIAS).to_dict()
        if preset == "high_performance":
            return self.service.activate_high_performance().to_dict()
        return {"ok": False, "error": f"Unknown preset: {preset}"}

    def delete_scheme(self, guid: str) -> dict[str, Any]:
        return self.service.delete_scheme(guid).to_dict()

    def clean_duplicates(self) -> dict[str, Any]:
        """Deletes duplicate imported power schemes while keeping the active or first copy."""
        list_res = self.service.list_schemes()
        if not list_res.ok:
            return list_res.to_dict()

        schemes = (list_res.data or {}).get("schemes") or []
        by_name: dict[str, list[dict[str, Any]]] = {}
        for s in schemes:
            by_name.setdefault(s["name"].lower(), []).append(s)

        deleted: list[dict[str, Any]] = []
        errors: list[str] = []
        for group in by_name.values():
            if len(group) <= 1:
                continue
            # Keep active scheme if one is active, otherwise keep the first
            keep = next((s for s in group if s.get("active")), group[0])
            for s in group:
                if s["guid"] == keep["guid"]:
                    continue
                res = self.service.delete_scheme(s["guid"])
                deleted.append({"guid": s["guid"], "name": s["name"], "result": res.to_dict()})
                if not res.ok:
                    errors.append(res.error or f"Failed to delete {s['guid']}")

        return {
            "ok": len(errors) == 0,
            "deleted_count": sum(1 for d in deleted if d["result"]["ok"]),
            "deleted": deleted,
            "error": "; ".join(errors) if errors else None,
        }

    def restore_ultimate_performance(self, activate: bool = False) -> dict[str, Any]:
        return self.service.restore_ultimate_performance(activate=activate).to_dict()

    def query_scheme(self, guid: str) -> dict[str, Any]:
        return self.service.query_scheme(guid).to_dict()

    def export_scheme(self, guid: str, suggested_name: str = "powerplan") -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "Window not ready"}
        safe_name = "".join(c for c in suggested_name if c not in r'\/:*?"<>|').strip() or "powerplan"
        selection = self._window.create_file_dialog(
            webview.FileDialog.SAVE,
            directory=str(self._get_plans_dir()),
            save_filename=f"{safe_name}.pow",
            file_types=("Power Plan (*.pow)", "All files (*.*)"),
        )
        if not selection:
            return {"ok": False, "cancelled": True}
        dest = selection[0] if isinstance(selection, (list, tuple)) else str(selection)
        return self.service.export_scheme(guid, dest).to_dict()

    def pick_pow_file(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "path": None}
        selection = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            directory=str(self._get_plans_dir()),
            allow_multiple=False,
            file_types=("Power Plan (*.pow)", "All files (*.*)"),
        )
        if selection and len(selection) > 0:
            return {"ok": True, "path": selection[0]}
        return {"ok": False, "path": None}

    def pick_plans_folder(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "path": None}
        selection = self._window.create_file_dialog(
            webview.FileDialog.FOLDER,
            directory=str(self._get_plans_dir()),
            allow_multiple=False,
        )
        if selection and len(selection) > 0:
            folder = selection[0]
            self.settings.data["plans_dir"] = folder
            self.settings.save()
            return {"ok": True, "path": folder}
        return {"ok": False, "path": None}

    def reset_plans_folder(self) -> dict[str, Any]:
        self.settings.data["plans_dir"] = str(DEFAULT_PLANS_DIR)
        self.settings.save()
        return {"ok": True, "path": str(DEFAULT_PLANS_DIR)}

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        if "activate_on_import" in patch:
            self.settings.data["activate_on_import"] = bool(patch["activate_on_import"])
        if "plans_dir" in patch and isinstance(patch["plans_dir"], str):
            self.settings.data["plans_dir"] = patch["plans_dir"]
        self.settings.save()
        return dict(self.settings.data)


def main() -> None:
    api = DesktopApi()
    index_file = WEB_DIR / "index.html"
    window = webview.create_window(
        APP_TITLE,
        url=index_file.as_uri(),
        js_api=api,
        width=1220,
        height=800,
        min_size=(940, 620),
        background_color="#0d1117",
    )
    api.attach_window(window)
    webview.start(debug=False)


if __name__ == "__main__":
    main()
