"""Lightweight pure-Python parser for Windows .pow (regf registry hive) files."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

CPU_SUBGROUP = "54533251-82be-4824-96c1-47b60b740d00"
IDLE_DISABLE_SETTING = "5d76a2ca-e8c0-402f-a133-2158492d58ad"
MIN_PROC_SETTING = "893dee8e-2bef-41e0-89c6-b55d0929964c"
MAX_PROC_SETTING = "bc5038f7-23e0-4960-96da-33abaf5931ec"
BOOST_MODE_SETTING = "be337238-0d82-4146-a960-4f3749d470c7"

BOOST_LABELS = {
    0: "Disabled",
    1: "Enabled",
    2: "Aggressive",
    3: "Efficient Enabled",
    4: "Efficient Aggressive",
    5: "Aggressive at Guaranteed",
    6: "Efficient Aggressive at Guaranteed",
}


def inspect_pow_file(path: Path) -> dict[str, Any] | None:
    """Reads a .pow regf hive and extracts FriendlyName, Description, and key CPU settings."""
    try:
        data = path.read_bytes()
    except OSError:
        return None

    if len(data) < 0x1028 or data[:4] != b"regf":
        return None

    root_off = 0x1000 + struct.unpack_from("<I", data, 0x24)[0]

    def cell(rel_off: int) -> bytes | None:
        if rel_off == 0xFFFFFFFF or rel_off == 0:
            return None
        off = 0x1000 + rel_off
        if off + 4 > len(data):
            return None
        sz = struct.unpack_from("<i", data, off)[0]
        if sz >= 0:
            return None
        return data[off + 4 : off + (-sz)]

    def read_vk(rel_off: int) -> tuple[str, Any] | None:
        c = cell(rel_off)
        if not c or len(c) < 20 or c[:2] != b"vk":
            return None
        name_len, data_len, data_off, val_type, flags = struct.unpack_from("<HIIIH", c, 2)
        name = ""
        if name_len > 0 and 20 + name_len <= len(c):
            raw_n = c[20 : 20 + name_len]
            name = (
                raw_n.decode("ascii", errors="replace")
                if (flags & 1)
                else raw_n.decode("utf-16le", errors="replace")
            )
        inline = bool(data_len & 0x80000000)
        real_len = data_len & 0x7FFFFFFF
        if inline:
            raw_val = c[8 : 8 + min(real_len, 4)]
        else:
            vc = cell(data_off)
            raw_val = vc[:real_len] if vc else b""

        if val_type == 4 and len(raw_val) >= 4:
            val: Any = struct.unpack_from("<I", raw_val, 0)[0]
        elif val_type in (1, 2):
            val = raw_val.decode("utf-16le", errors="replace").rstrip("\x00")
        else:
            val = raw_val
        return name, val

    def read_subkeys(list_rel_off: int) -> list[int]:
        c = cell(list_rel_off)
        if not c or len(c) < 4:
            return []
        sig = c[:2]
        count = struct.unpack_from("<H", c, 2)[0]
        out: list[int] = []
        if sig in (b"lf", b"lh"):
            for i in range(count):
                if 4 + i * 8 + 4 <= len(c):
                    out.append(struct.unpack_from("<I", c, 4 + i * 8)[0])
        elif sig == b"li":
            for i in range(count):
                if 4 + i * 4 + 4 <= len(c):
                    out.append(struct.unpack_from("<I", c, 4 + i * 4)[0])
        elif sig == b"ri":
            for i in range(count):
                if 4 + i * 4 + 4 <= len(c):
                    out.extend(read_subkeys(struct.unpack_from("<I", c, 4 + i * 4)[0]))
        return out

    def read_nk(off: int) -> dict[str, Any] | None:
        if off + 4 > len(data):
            return None
        sz = struct.unpack_from("<i", data, off)[0]
        if sz >= 0:
            return None
        c = data[off + 4 : off + (-sz)]
        if len(c) < 76 or c[:2] != b"nk":
            return None
        flags = struct.unpack_from("<H", c, 2)[0]
        sub_count = struct.unpack_from("<I", c, 20)[0]
        sub_list_off = struct.unpack_from("<I", c, 28)[0]
        val_count = struct.unpack_from("<I", c, 36)[0]
        val_list_off = struct.unpack_from("<I", c, 40)[0]
        name_len = struct.unpack_from("<H", c, 72)[0]
        raw_name = c[76 : 76 + name_len]
        name = (
            raw_name.decode("ascii", errors="replace")
            if (flags & 0x20)
            else raw_name.decode("utf-16le", errors="replace")
        )

        vals: dict[str, Any] = {}
        if val_count > 0 and val_list_off != 0xFFFFFFFF:
            vc = cell(val_list_off)
            if vc:
                for i in range(val_count):
                    if i * 4 + 4 <= len(vc):
                        kv = read_vk(struct.unpack_from("<I", vc, i * 4)[0])
                        if kv:
                            vals[kv[0]] = kv[1]

        children: dict[str, dict[str, Any]] = {}
        if sub_count > 0 and sub_list_off != 0xFFFFFFFF:
            for cr in read_subkeys(sub_list_off):
                ch = read_nk(0x1000 + cr)
                if ch:
                    children[ch["name"].lower()] = ch
        return {"name": name, "values": vals, "children": children}

    root = read_nk(root_off)
    if not root:
        return None

    def _clean_resource_str(val: str) -> str:
        # Strip Windows resource prefixes like "@%SystemRoot%\system32\powrprof.dll,-19,Ultimate Performance"
        if val.startswith("@") and "," in val:
            return val.rsplit(",", 1)[-1].strip()
        return val

    friendly_name = _clean_resource_str(str(root["values"].get("FriendlyName") or "").strip())
    description = _clean_resource_str(str(root["values"].get("Description") or "").strip())

    cpu_children = root["children"].get(CPU_SUBGROUP, {}).get("children", {})
    idle_ac = cpu_children.get(IDLE_DISABLE_SETTING, {}).get("values", {}).get("ACSettingIndex")
    min_ac = cpu_children.get(MIN_PROC_SETTING, {}).get("values", {}).get("ACSettingIndex")
    max_ac = cpu_children.get(MAX_PROC_SETTING, {}).get("values", {}).get("ACSettingIndex")
    boost_ac = cpu_children.get(BOOST_MODE_SETTING, {}).get("values", {}).get("ACSettingIndex")

    setting_count = sum(len(ch.get("children", {})) for ch in root["children"].values())

    return {
        "friendly_name": friendly_name,
        "description": description,
        "idle_disable": idle_ac if isinstance(idle_ac, int) else None,
        "min_proc": min_ac if isinstance(min_ac, int) else None,
        "max_proc": max_ac if isinstance(max_ac, int) else None,
        "boost_mode": boost_ac if isinstance(boost_ac, int) else None,
        "boost_label": BOOST_LABELS.get(boost_ac) if isinstance(boost_ac, int) else None,
        "setting_count": setting_count,
    }
