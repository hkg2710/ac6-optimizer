"""Read-only parser for Armored Core VI PC save files (AC60000.sl2)."""

from __future__ import annotations

import hashlib
import json
import os
import struct
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .stats import ALL_SLOTS

SL2_AES_KEY = bytes([
    0xB1, 0x56, 0x87, 0x9F, 0x13, 0x48, 0x97, 0x98,
    0x70, 0x05, 0xC4, 0x87, 0x00, 0xAE, 0xF8, 0x79,
])
IV_SIZE = 0x10
CHECKSUM_TAIL = 0x0C + 0x10  # 12 bytes padding + 16 bytes MD5

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
with (DATA_DIR / "id_map.json").open(encoding="utf-8") as _f:
    ID_MAP: dict[str, dict[str, str]] = json.load(_f)

UNIT_IDS: dict[int, str] = {int(k): v for k, v in ID_MAP["Unit"].items()}
HEAD_IDS: dict[int, str] = {int(k): v for k, v in ID_MAP["Head"].items()}
CORE_IDS: dict[int, str] = {int(k): v for k, v in ID_MAP["Core"].items()}
ARMS_IDS: dict[int, str] = {int(k): v for k, v in ID_MAP["Arms"].items()}
LEGS_IDS: dict[int, str] = {int(k): v for k, v in ID_MAP["Legs"].items()}
BOOSTER_IDS: dict[int, str] = {int(k): v for k, v in ID_MAP["Booster"].items()}
FCS_IDS: dict[int, str] = {int(k): v for k, v in ID_MAP["FCS"].items()}
GENERATOR_IDS: dict[int, str] = {int(k): v for k, v in ID_MAP["Generator"].items()}

# EquipData offsets (relative to EquipData payload start) verified against AC60000.sl2
EQ_SLOT_OFFSETS: list[tuple[str, int, dict[int, str]]] = [
    ("leftArm", 0xEC, UNIT_IDS),
    ("rightArm", 0xF0, UNIT_IDS),
    ("leftBack", 0xF4, UNIT_IDS),
    ("rightBack", 0xF8, UNIT_IDS),
    ("head", 0x134, HEAD_IDS),
    ("core", 0x138, CORE_IDS),
    ("arms", 0x13C, ARMS_IDS),
    ("legs", 0x140, LEGS_IDS),
    ("booster", 0x148, BOOSTER_IDS),
    ("generator", 0x14C, GENERATOR_IDS),
    ("fcs", 0x150, FCS_IDS),
]
EQ_INVENTORY_OFFSET = 0x290
EQ_INVENTORY_MAX_SLOTS = 1024
UNIT_NONE_SENTINELS = {299100, 299300, 0xFFFFFFFF}


def discover_save_files() -> list[dict[str, Any]]:
    """Find AC60000.sl2 files inside the default Steam %APPDATA%\\ArmoredCore6 folder."""
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return []
    root = Path(appdata) / "ArmoredCore6"
    if not root.is_dir():
        return []
    results = []
    for p in sorted(root.glob("*/AC60000.sl2")):
        try:
            st = p.stat()
            results.append({
                "path": str(p),
                "steam_id": p.parent.name,
                "size": st.st_size,
                "mtime": st.st_mtime,
            })
        except OSError:
            continue
    results.sort(key=lambda x: x["mtime"], reverse=True)
    return results


def _decrypt_entry(raw: bytes) -> bytes:
    if len(raw) < IV_SIZE + CHECKSUM_TAIL + 16:
        raise ValueError("Dữ liệu USER_DATA quá ngắn hoặc bị hỏng.")
    iv = raw[:IV_SIZE]
    ct = raw[IV_SIZE:]
    if len(ct) % 16 != 0:
        raise ValueError("Kích thước dữ liệu mã hóa không hợp lệ (không chia hết cho 16).")
    dec = Cipher(algorithms.AES(SL2_AES_KEY), modes.CBC(iv)).decryptor()
    return dec.update(ct) + dec.finalize()


def _extract_user_data0(buf: bytes) -> tuple[bytes, bool]:
    """Read BND4 container and decrypt USER_DATA000 (read-only)."""
    if buf[:4] != b"BND4":
        raise ValueError("File không đúng định dạng save AC6 (thiếu header BND4).")
    if len(buf) < 0x60:
        raise ValueError("Header BND4 bị cắt cụt.")
    file_count = struct.unpack_from("<i", buf, 0x0C)[0]
    if file_count <= 0 or file_count > 64:
        raise ValueError(f"Số entry BND4 không hợp lệ: {file_count}.")

    entry_offset = 0x40
    size, data_off = struct.unpack_from("<qI", buf, entry_offset + 8)
    if size <= 0 or data_off < 0 or data_off + size > len(buf):
        raise ValueError("Offset/kích thước USER_DATA000 vượt ngoài kích thước file.")
    raw = buf[data_off : data_off + size]
    pt = _decrypt_entry(raw)

    checksum_end = len(pt) - CHECKSUM_TAIL
    expected_md5 = pt[checksum_end : checksum_end + 16]
    actual_md5 = hashlib.md5(pt[4:checksum_end]).digest()
    return pt, (expected_md5 == actual_md5)


def _find_section(blob: bytes, section_name: str, start: int = 0) -> bytes | None:
    """Locate a named FromSoftware 32-byte section header and return its payload."""
    needle = section_name.encode("ascii") + b"\x00"
    pos = start
    while True:
        idx = blob.find(needle, pos)
        if idx == -1 or idx + 32 > len(blob):
            return None
        # Header must be null-padded ASCII in bytes [len(name)..16)
        name_field = blob[idx : idx + 16]
        size = struct.unpack_from("<I", blob, idx + 16)[0]
        if (
            name_field.startswith(needle)
            and all(b == 0 for b in name_field[len(needle) :])
            and idx + 32 + size <= len(blob)
        ):
            return blob[idx + 32 : idx + 32 + size]
        pos = idx + 1


def _unit_slot_for_id(unit_id: int) -> str | None:
    prefix = unit_id // 1_000_000
    return {
        10: "rightArm",
        15: "leftArm",
        20: "leftArm",
        25: "leftBack",
        30: "rightBack",
        35: "leftBack",
    }.get(prefix)


def parse_save_bytes(buf: bytes, source_label: str = "uploaded.sl2") -> dict[str, Any]:
    """Parse an AC60000.sl2 byte buffer without modifying anything."""
    try:
        return _parse_save_bytes_inner(buf, source_label=source_label)
    except struct.error as exc:
        raise ValueError("Dữ liệu save AC6 bị hỏng hoặc sai cấu trúc.") from exc


def _parse_save_bytes_inner(buf: bytes, source_label: str = "uploaded.sl2") -> dict[str, Any]:
    pt, md5_ok = _extract_user_data0(buf)
    gdm = _find_section(pt, "GameDataMan", start=4)
    if gdm is None:
        raise ValueError("Không tìm thấy section GameDataMan trong USER_DATA000.")

    equip_data = _find_section(gdm, "EquipData")
    if equip_data is None or len(equip_data) < EQ_INVENTORY_OFFSET + 16:
        raise ValueError("Không tìm thấy section EquipData hợp lệ trong file save.")

    # Equipped AC build
    equipped: dict[str, str | None] = {s: None for s in ALL_SLOTS}
    for slot, rel_off, table in EQ_SLOT_OFFSETS:
        val = struct.unpack_from("<I", equip_data, rel_off)[0]
        if val in UNIT_NONE_SENTINELS:
            equipped[slot] = None
        else:
            equipped[slot] = table.get(val)

    # Owned parts tracked strictly per slot (AC6 separates R/L arm & R/L back purchases!)
    owned: dict[str, set[str]] = {s: set() for s in ALL_SLOTS}

    max_slots = min(
        EQ_INVENTORY_MAX_SLOTS,
        (len(equip_data) - EQ_INVENTORY_OFFSET) // 16,
    )
    for i in range(max_slots):
        off = EQ_INVENTORY_OFFSET + i * 16
        tag, raw_id, qty, order = struct.unpack_from("<IIII", equip_data, off)
        if tag == 0xFFFFFFFF and raw_id == 0xFFFFFFFF:
            continue
        if qty == 0 and order == 0:
            continue

        hi = raw_id & 0xF0000000
        lo = raw_id & 0x0FFFFFFF
        if hi == 0x00000000:
            if lo in UNIT_IDS:
                slot = _unit_slot_for_id(lo)
                if slot:
                    owned[slot].add(UNIT_IDS[lo])
        elif hi == 0x10000000:
            if lo in HEAD_IDS:
                owned["head"].add(HEAD_IDS[lo])
            elif lo in CORE_IDS:
                owned["core"].add(CORE_IDS[lo])
            elif lo in ARMS_IDS:
                owned["arms"].add(ARMS_IDS[lo])
            elif lo in LEGS_IDS:
                owned["legs"].add(LEGS_IDS[lo])
        elif hi == 0x50000000:
            if lo in GENERATOR_IDS:
                owned["generator"].add(GENERATOR_IDS[lo])
        elif hi == 0x60000000:
            if lo in BOOSTER_IDS:
                owned["booster"].add(BOOSTER_IDS[lo])
        elif hi == 0x70000000:
            if lo in FCS_IDS:
                owned["fcs"].add(FCS_IDS[lo])

    # Check OS Tuning section (OsReinforce)
    os_sec = _find_section(gdm, "OsReinforce")
    if os_sec is None:
        os_status = "missing"
        os_message = "Không tìm thấy dữ liệu OS Tuning trong save — bạn có thể chỉnh tay bên dưới."
    elif all(b == 0 for b in os_sec):
        os_status = "empty"
        os_message = "Save hiện chưa mở khóa OS Tuning nào (toàn bộ cấp 0)."
    else:
        # shortcut: public AC6 save spec does not document exact byte-to-skill ordering inside the 80-byte OsReinforce blob; prompt user to confirm OS Tuning sliders manually when non-zero.
        os_status = "present_manual"
        os_message = (
            "Save đã có dữ liệu OS Tuning. Do thứ tự byte của OsReinforce chưa được "
            "xác minh công khai đầy đủ, vui lòng chỉnh lại mức OS Tuning bên dưới để tính sát thương chính xác nhất."
        )

    # Sanity-check AP against PlayerBasicInfo if available
    pbi = _find_section(gdm, "PlayerBasicInfo")
    save_ap = None
    if pbi and len(pbi) >= 0x10:
        save_ap = struct.unpack_from("<I", pbi, 0x08)[0]

    # Always allow "(NOTHING)" in weapon/expansion slots conceptually (handled by optimizer)
    owned_sorted = {k: sorted(v) for k, v in owned.items()}
    unique_count = len({n for k, vs in owned_sorted.items() for n in vs})

    return {
        "source": source_label,
        "md5_ok": md5_ok,
        "save_ap": save_ap,
        "equipped": equipped,
        "owned": owned_sorted,
        "owned_counts": {k: len(v) for k, v in owned_sorted.items()},
        "unique_parts_count": unique_count,
        "os_status": os_status,
        "os_message": os_message,
        "warnings": [] if md5_ok else ["Cảnh báo: Checksum MD5 của USER_DATA000 không khớp."],
    }


def parse_save_file(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Không tìm thấy file save: {p}")
    st = p.stat()
    buf = p.read_bytes()
    result = parse_save_bytes(buf, source_label=str(p))
    result["mtime"] = st.st_mtime
    result["size"] = st.st_size
    return result
