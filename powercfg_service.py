"""Backend service wrapping Windows powercfg CLI, .pow catalog, and system detection."""

from __future__ import annotations

import ctypes
import os
import platform
import re
import subprocess
import winreg
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pow_parser import inspect_pow_file

GUID_RE = re.compile(r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})")
LIST_LINE_RE = re.compile(
    r"Power Scheme GUID:\s*([0-9a-fA-F-]{36})\s*\((.+?)\)\s*(\*)?\s*$"
)

ULTIMATE_PERF_GUID = "e9a42b02-d5df-448d-aa00-03f14749eb61"
BALANCED_ALIAS = "SCHEME_BALANCED"
HIGH_PERF_ALIAS = "SCHEME_MIN"
BUILTIN_BALANCED_GUID = "381b4222-f694-41f0-9685-ff5bb260df2e"
BUILTIN_HIGH_PERF_GUID = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"

RECOMMENDED_HIVE_NAMES = {
    "high performance intel",
    "intel with boost",
    "everythingtech's ultra low latency",
    "everythingtech's low latency",
    "ggos desktop gaming",
    "revision™ extreme performance",
    "hone ultimate power plan",
    "main power plan",
    "extreme power saver",
}

AMD_KEYWORDS = ("ryzen", "1usmus", "zen2", "zen3", "zen ", "pstate", "corelimit", "amd")
LEGACY_OS_KEYWORDS = ("windows 7", "win7", "win 7", "windows 10", "win10", "win 10")
PERF_KEYWORDS = ("performance", "ultimate", "max", "boost", "gaming", "fps", "turbo", "overclock", "latency")
BALANCED_KEYWORDS = ("balanced", "idle", "saver", "eco", "quiet", "cool", "battery", "laptop")


@dataclass
class CommandResult:
    ok: bool
    command: str
    returncode: int
    stdout: str
    stderr: str
    data: Any = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "command": self.command,
            "returncode": self.returncode,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "data": self.data,
            "error": self.error,
        }


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_byte),
        ("BatteryFlag", ctypes.c_byte),
        ("BatteryLifePercent", ctypes.c_byte),
        ("SystemStatusFlag", ctypes.c_byte),
        ("BatteryLifeTime", ctypes.c_ulong),
        ("BatteryFullLifeTime", ctypes.c_ulong),
    ]


class PowerCfgService:
    """Executes powercfg commands, scans .pow files, and detects hardware context."""

    def _run(self, args: list[str], timeout: int = 20) -> CommandResult:
        cmd_list = ["powercfg", *args]
        cmd_str = subprocess.list2cmdline(cmd_list)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.run(
                cmd_list,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                creationflags=creationflags,
            )
            stdout = (proc.stdout or "").strip()
            stderr = (proc.stderr or "").strip()
            ok = proc.returncode == 0
            err = None if ok else (stderr or stdout or f"powercfg exited with code {proc.returncode}")
            return CommandResult(
                ok=ok,
                command=cmd_str,
                returncode=proc.returncode,
                stdout=stdout,
                stderr=stderr,
                error=err,
            )
        except Exception as exc:
            return CommandResult(
                ok=False,
                command=cmd_str,
                returncode=-1,
                stdout="",
                stderr="",
                error=str(exc),
            )

    def get_system_info(self) -> dict[str, Any]:
        """Collects CPU, OS build, motherboard, and desktop/laptop form factor."""
        cpu_name = platform.processor() or "Unknown CPU"
        cpu_vendor = "Unknown"
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as key:
                cpu_name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
                cpu_name = str(cpu_name).strip()
        except OSError:
            pass

        lower_cpu = cpu_name.lower()
        if "intel" in lower_cpu:
            cpu_vendor = "Intel"
        elif "amd" in lower_cpu or "ryzen" in lower_cpu:
            cpu_vendor = "AMD"

        board_manufacturer = ""
        board_product = ""
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\BIOS",
            ) as key:
                try:
                    board_manufacturer = str(winreg.QueryValueEx(key, "BaseBoardManufacturer")[0]).strip()
                except OSError:
                    pass
                try:
                    board_product = str(winreg.QueryValueEx(key, "BaseBoardProduct")[0]).strip()
                except OSError:
                    pass
        except OSError:
            pass

        ver = platform.version()
        build_num = 0
        try:
            build_num = int(ver.split(".")[-1])
        except (ValueError, IndexError):
            pass

        is_win11 = build_num >= 22000
        os_label = f"Windows {'11' if is_win11 else '10'} (Build {build_num or ver})"

        has_battery = False
        ac_online = True
        try:
            status = SYSTEM_POWER_STATUS()
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
                # BatteryFlag 128 = No system battery, 255 = Unknown
                has_battery = status.BatteryFlag not in (128, 255)
                ac_online = status.ACLineStatus == 1
        except Exception:
            pass

        return {
            "cpu_name": cpu_name,
            "cpu_vendor": cpu_vendor,
            "board": f"{board_manufacturer} {board_product}".strip() or "Unknown Board",
            "os_label": os_label,
            "os_build": build_num,
            "is_win11": is_win11,
            "form_factor": "Laptop" if has_battery else "Desktop",
            "has_battery": has_battery,
            "ac_online": ac_online,
        }

    def list_schemes(self) -> CommandResult:
        res = self._run(["-list"])
        schemes: list[dict[str, Any]] = []
        if res.ok:
            name_counts: dict[str, int] = {}
            parsed: list[dict[str, Any]] = []
            for line in res.stdout.splitlines():
                m = LIST_LINE_RE.search(line.strip())
                if not m:
                    continue
                guid = m.group(1).lower()
                name = m.group(2).strip()
                active = bool(m.group(3))
                name_counts[name.lower()] = name_counts.get(name.lower(), 0) + 1
                parsed.append(
                    {
                        "guid": guid,
                        "name": name,
                        "active": active,
                        "is_builtin_balanced": guid == BUILTIN_BALANCED_GUID,
                    }
                )
            for item in parsed:
                item["is_duplicate"] = name_counts.get(item["name"].lower(), 0) > 1
                schemes.append(item)
        res.data = {"schemes": schemes}
        return res

    def set_active(self, guid_or_alias: str) -> CommandResult:
        return self._run(["-setactive", guid_or_alias])

    def activate_high_performance(self) -> CommandResult:
        """Activates built-in High Performance, duplicating it first if hidden."""
        res = self._run(["-setactive", HIGH_PERF_ALIAS])
        if res.ok:
            return res
        dup = self._run(["-duplicatescheme", BUILTIN_HIGH_PERF_GUID])
        if not dup.ok:
            return dup
        match = GUID_RE.search(dup.stdout)
        guid = match.group(1).lower() if match else BUILTIN_HIGH_PERF_GUID
        act = self._run(["-setactive", guid])
        act.data = {"guid": guid, "duplicated": True}
        return act

    def import_pow(self, pow_path: str, activate: bool = False) -> CommandResult:
        path = Path(pow_path)
        if not path.exists():
            return CommandResult(
                ok=False,
                command=f'powercfg -import "{pow_path}"',
                returncode=-1,
                stdout="",
                stderr="",
                error=f"File not found: {pow_path}",
            )
        res = self._run(["-import", str(path)])
        if not res.ok:
            return res

        match = GUID_RE.search(res.stdout)
        guid = match.group(1).lower() if match else None
        res.data = {"guid": guid, "path": str(path), "activated": False}

        if activate and guid:
            act_res = self.set_active(guid)
            res.data["activated"] = act_res.ok
            res.data["activate_result"] = act_res.to_dict()
            if not act_res.ok:
                res.ok = False
                res.error = act_res.error
        return res

    def delete_scheme(self, guid: str) -> CommandResult:
        return self._run(["-delete", guid])

    def restore_ultimate_performance(self, activate: bool = False) -> CommandResult:
        res = self._run(["-duplicatescheme", ULTIMATE_PERF_GUID])
        if not res.ok:
            return res
        match = GUID_RE.search(res.stdout)
        guid = match.group(1).lower() if match else None
        res.data = {"guid": guid, "activated": False}
        if activate and guid:
            act_res = self.set_active(guid)
            res.data["activated"] = act_res.ok
            if not act_res.ok:
                res.ok = False
                res.error = act_res.error
        return res

    def export_scheme(self, guid: str, dest_path: str) -> CommandResult:
        return self._run(["-export", dest_path, guid])

    def query_scheme(self, guid: str) -> CommandResult:
        """Runs powercfg -query <guid> and parses subgroups and settings for inspection."""
        res = self._run(["-query", guid], timeout=25)
        if not res.ok:
            return res

        subgroups: list[dict[str, Any]] = []
        current_sub: dict[str, Any] | None = None
        current_setting: dict[str, Any] | None = None

        for raw_line in res.stdout.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("Subgroup GUID:"):
                m = re.search(r"Subgroup GUID:\s*([0-9a-fA-F-]{36})\s*\((.+)\)", line)
                current_sub = {
                    "guid": m.group(1) if m else "",
                    "name": m.group(2) if m else line,
                    "settings": [],
                }
                subgroups.append(current_sub)
                current_setting = None
            elif line.startswith("Power Setting GUID:") and current_sub is not None:
                m = re.search(r"Power Setting GUID:\s*([0-9a-fA-F-]{36})\s*\((.+)\)", line)
                current_setting = {
                    "guid": m.group(1) if m else "",
                    "name": m.group(2) if m else line,
                    "ac": "",
                    "dc": "",
                }
                current_sub["settings"].append(current_setting)
            elif line.startswith("Current AC Power Setting Index:") and current_setting is not None:
                current_setting["ac"] = line.split(":", 1)[1].strip()
            elif line.startswith("Current DC Power Setting Index:") and current_setting is not None:
                current_setting["dc"] = line.split(":", 1)[1].strip()

        res.data = {"guid": guid, "subgroups": subgroups}
        return res

    def scan_pow_library(self, folder: Path, sys_info: dict[str, Any]) -> list[dict[str, Any]]:
        """Scans and inspects .pow regf hives, enriching each with real settings and compatibility."""
        if not folder.exists() or not folder.is_dir():
            return []

        cpu_vendor = sys_info.get("cpu_vendor", "Unknown")
        is_win11 = bool(sys_info.get("is_win11", True))
        has_battery = bool(sys_info.get("has_battery", False))

        seen_recommended_sigs: set[tuple[Any, ...]] = set()
        items: list[dict[str, Any]] = []

        for entry in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_file() or entry.suffix.lower() != ".pow":
                continue

            fname_lower = entry.name.lower()
            stem = entry.stem
            size_bytes = entry.stat().st_size
            size_kb = max(1, round(size_bytes / 1024))

            inspected = inspect_pow_file(entry) or {}
            friendly_name = inspected.get("friendly_name") or ""
            description = inspected.get("description") or ""
            idle_disable = inspected.get("idle_disable")
            min_proc = inspected.get("min_proc")
            max_proc = inspected.get("max_proc")
            boost_mode = inspected.get("boost_mode")
            boost_label = inspected.get("boost_label")
            setting_count = inspected.get("setting_count", 0)

            combined_text = f"{fname_lower} {friendly_name.lower()} {description.lower()}"
            is_amd = any(k in combined_text for k in AMD_KEYWORDS)
            is_intel = "intel" in combined_text
            is_legacy_os = any(k in combined_text for k in LEGACY_OS_KEYWORDS)
            is_perf = any(k in combined_text for k in PERF_KEYWORDS)
            is_balanced = any(k in combined_text for k in BALANCED_KEYWORDS)
            is_guid_name = bool(GUID_RE.fullmatch(stem))

            recommended = False
            compat = "compatible"
            warnings: list[str] = []

            if cpu_vendor == "Intel" and is_amd:
                compat = "mismatch"
                warnings.append("AMD/Ryzen plan — skip on Intel CPU")
            elif cpu_vendor == "AMD" and is_intel:
                compat = "mismatch"
                warnings.append("Intel-specific plan — skip on AMD CPU")
            elif is_legacy_os and is_win11:
                compat = "warning"
                warnings.append("Made for older Windows 7/10")

            if idle_disable == 1:
                if compat == "compatible":
                    compat = "warning"
                warnings.append("Idle disabled (high idle heat/power)")
            if boost_mode == 0:
                if compat == "compatible":
                    compat = "warning"
                warnings.append("Turbo Boost disabled (caps CPU at base clock)")
            if max_proc is not None and max_proc < 100:
                if compat == "compatible":
                    compat = "warning"
                warnings.append(f"Max CPU capped at {max_proc}%")

            # Recommend only genuinely clean, verified plans
            boost_ok = boost_mode in (1, 2, 3, 4, 5, 6)
            idle_ok = idle_disable != 1
            max_ok = max_proc is None or max_proc == 100
            if compat == "compatible" and idle_ok and max_ok and boost_ok and (
                setting_count >= 15 or (cpu_vendor == "AMD" and is_amd and setting_count >= 6)
            ):
                fn_l = friendly_name.lower()
                is_curated = fn_l in RECOMMENDED_HIVE_NAMES or (
                    (cpu_vendor == "Intel" and is_intel) or (cpu_vendor == "AMD" and is_amd)
                )
                if is_curated:
                    sig = (fn_l, setting_count, boost_mode, idle_disable, min_proc)
                    if sig not in seen_recommended_sigs:
                        seen_recommended_sigs.add(sig)
                        recommended = True

            # Build informative summary note from actual inspected hive
            facts: list[str] = []
            if friendly_name and (is_guid_name or friendly_name.lower() != stem.lower()):
                facts.append(f'Internal: "{friendly_name}"')
            if boost_label:
                facts.append(f"Boost: {boost_label}")
            if idle_disable == 0:
                facts.append("Idle: Enabled")
            if min_proc is not None:
                facts.append(f"Min CPU: {min_proc}%")
            if setting_count:
                facts.append(f"{setting_count} settings")

            if warnings:
                note = " • ".join(warnings + facts[:2])
            elif facts:
                note = " • ".join(facts)
            elif has_battery and is_perf:
                note = "High performance — use while plugged in on laptop"
            else:
                note = entry.name

            categories: list[str] = []
            if recommended:
                categories.append("recommended")
            if is_intel:
                categories.append("intel")
            if is_amd:
                categories.append("amd")
            if is_perf:
                categories.append("performance")
            if is_balanced:
                categories.append("balanced")
            if is_legacy_os:
                categories.append("legacy")

            items.append(
                {
                    "filename": entry.name,
                    "name": friendly_name if (is_guid_name and friendly_name) else stem,
                    "friendly_name": friendly_name,
                    "path": str(entry),
                    "size_bytes": size_bytes,
                    "size_kb": size_kb,
                    "recommended": recommended,
                    "compat": compat,
                    "note": note,
                    "categories": categories,
                    "setting_count": setting_count,
                }
            )

        return items
