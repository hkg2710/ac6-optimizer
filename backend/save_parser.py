"""Read-only parser for Armored Core VI PC save files (AC60000.sl2)."""

from __future__ import annotations

import hashlib
import json
import os
import struct
from pathlib import Path
from typing import Any, Callable

from .arena import ARENA_LIST
from .missions import MISSION_CATALOG, MISSIONS_LIST
from .stats import ALL_SLOTS, CATALOG

SL2_AES_KEY = bytes([
    0xB1, 0x56, 0x87, 0x9F, 0x13, 0x48, 0x97, 0x98,
    0x70, 0x05, 0xC4, 0x87, 0x00, 0xAE, 0xF8, 0x79,
])
IV_SIZE = 0x10
CHECKSUM_TAIL = 0x0C + 0x10  # 16 bytes MD5 + 12 bytes padding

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
# Verified against param/EquipParamWeapon.param (matches scripts/build_arena_data.py)
EXPANSION_IDS: dict[int, str] = {
    75000000: "ASSAULT ARMOR",
    75010000: "PULSE ARMOR",
    75020000: "PULSE PROTECTION",
    75030000: "TERMINAL ARMOR",
}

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
    ("expansion", 0x118, EXPANSION_IDS),
]
EQ_INVENTORY_OFFSET = 0x290
EQ_INVENTORY_MAX_SLOTS = 1024
UNIT_NONE_SENTINELS = {299100, 299300, 0xFFFFFFFF}

# OsReinforce (80 bytes = <20I) in OsReinforce.param ID-ascending order.
# Indices [0]=10, [5]=1010, [9]=2020, [12]=5010, [13]=5020, [14]=5030, [16]=5050, [18]=5070 verified on real AC60000.sl2 + in-game UI;
# shortcut: [1]=20 (energy) and [2]=30 (explosive) follow param ID/textId order, confirm with a save diff if ever mismatched.
OS_REINFORCE_SIZE = 80
OS_REINFORCE_SLOTS: tuple[tuple[str, int, str | None], ...] = (
    ("kinetic", 5, None),              # [0] id=10
    ("energy", 5, None),               # [1] id=20
    ("explosive", 5, None),            # [2] id=30
    ("melee", 3, None),                # [3] id=40
    ("direct_hit", 3, None),           # [4] id=50
    ("mitigation", 5, None),           # [5] id=1010
    ("_unused_1011", 5, None),         # [6] id=1011
    ("_unused_1012", 5, None),         # [7] id=1012
    ("_unused_1013", 5, None),         # [8] id=1013
    ("repair_kits", 4, None),          # [9] id=2020
    ("access_speed", 2, None),         # [10] id=3010
    ("weight_control", 1, None),       # [11] id=4010
    ("assault_armor", 3, "ASSAULT ARMOR"),       # [12] id=5010
    ("pulse_armor", 2, "PULSE ARMOR"),           # [13] id=5020
    ("pulse_protection", 3, "PULSE PROTECTION"), # [14] id=5030
    ("terminal_armor", 1, "TERMINAL ARMOR"),     # [15] id=5040
    ("boost_kick", 1, None),           # [16] id=5050
    ("manual_aim", 1, None),           # [17] id=5060
    ("weapon_bay", 1, None),           # [18] id=5070
    ("quick_turn", 1, None),           # [19] id=5080
)


def parse_os_reinforce(os_sec: bytes | None) -> tuple[str, str, dict[str, Any] | None]:
    """Decode the 80-byte OsReinforce section (<20I) into OS Tuning levels and unlocks."""
    if os_sec is None:
        return "missing", "No OS Tuning data found in save — you can adjust it manually below.", None
    if len(os_sec) != OS_REINFORCE_SIZE:
        return (
            "present_manual",
            "This save contains OS Tuning data in an unexpected format — please set your OS Tuning sliders below.",
            None,
        )
    vals = struct.unpack("<20I", os_sec)
    if all(v == 0 for v in vals):
        return "empty", "No OS Tuning upgrades unlocked in this save yet (all level 0).", None

    os_tuning: dict[str, Any] = {
        "kinetic": 0,
        "energy": 0,
        "explosive": 0,
        "melee": 0,
        "direct_hit": 0,
        "mitigation": 0,
        "weapon_bay": False,
        "expansions": [],
        "repair_kits": 0,
        "access_speed": 0,
        "boost_kick": False,
        "weight_control": False,
        "manual_aim": False,
        "quick_turn": False,
    }
    bool_keys = {"weapon_bay", "boost_kick", "weight_control", "manual_aim", "quick_turn"}
    for idx, (key, max_lv, exp_name) in enumerate(OS_REINFORCE_SLOTS):
        if key.startswith("_"):
            continue
        lvl = min(max_lv, vals[idx])
        if exp_name is not None:
            if lvl > 0:
                os_tuning["expansions"].append(exp_name)
        elif key in bool_keys:
            os_tuning[key] = lvl > 0
        else:
            os_tuning[key] = lvl

    summary_parts: list[str] = []
    for k, label in (
        ("kinetic", "Kin"), ("energy", "EN"), ("explosive", "Exp"),
        ("melee", "Melee"), ("direct_hit", "DH"), ("mitigation", "Mit"),
    ):
        if os_tuning[k]:
            summary_parts.append(f"{label} Lv.{os_tuning[k]}")
    if os_tuning["weapon_bay"]:
        summary_parts.append("Weapon Bay")
    if os_tuning["expansions"]:
        summary_parts.append(", ".join(os_tuning["expansions"]))
    msg = (
        f"Auto-loaded OS Tuning from save ({'; '.join(summary_parts)})."
        if summary_parts
        else "Auto-loaded OS Tuning from save (utility unlocks only)."
    )
    return "parsed", msg, os_tuning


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
        raise ValueError("USER_DATA payload is too short or corrupted.")
    iv = raw[:IV_SIZE]
    ct = raw[IV_SIZE:]
    if len(ct) % 16 != 0:
        raise ValueError("Invalid encrypted payload size (not a multiple of 16 bytes).")
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    except ImportError as exc:
        raise RuntimeError("cryptography is required when decrypt_fn is not provided.") from exc
    dec = Cipher(algorithms.AES(SL2_AES_KEY), modes.CBC(iv)).decryptor()
    return dec.update(ct) + dec.finalize()


def _extract_user_data0(buf: bytes, decrypt_fn: Callable[[bytes], bytes] | None = None) -> tuple[bytes, bool]:
    """Read BND4 container and decrypt USER_DATA000 (read-only)."""
    if buf[:4] != b"BND4":
        raise ValueError("Not a valid AC6 save file (missing BND4 header).")
    if len(buf) < 0x60:
        raise ValueError("Truncated BND4 header.")
    file_count = struct.unpack_from("<i", buf, 0x0C)[0]
    if file_count <= 0 or file_count > 64:
        raise ValueError(f"Invalid BND4 entry count: {file_count}.")

    entry_offset = 0x40
    size, data_off = struct.unpack_from("<qI", buf, entry_offset + 8)
    if size <= 0 or data_off < 0x60 or data_off + size > len(buf):
        raise ValueError("USER_DATA000 offset/size exceeds file bounds.")
    raw = buf[data_off : data_off + size]
    pt = decrypt_fn(raw) if decrypt_fn is not None else _decrypt_entry(raw)
    if len(pt) < CHECKSUM_TAIL + 16:
        raise ValueError("Decrypted USER_DATA payload is too short or corrupted.")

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


def parse_decrypted_user_data0(pt: bytes, source_label: str = "uploaded.sl2") -> dict[str, Any]:
    """Parse an already-decrypted USER_DATA000 payload (verifies MD5 tail, read-only)."""
    if len(pt) < CHECKSUM_TAIL + 16:
        raise ValueError("Decrypted USER_DATA payload is too short or corrupted.")
    checksum_end = len(pt) - CHECKSUM_TAIL
    expected_md5 = pt[checksum_end : checksum_end + 16]
    actual_md5 = hashlib.md5(pt[4:checksum_end]).digest()
    try:
        return _parse_decrypted_user_data0(pt, expected_md5 == actual_md5, source_label)
    except struct.error as exc:
        raise ValueError("Corrupted or malformed AC6 save data.") from exc


def parse_save_bytes(
    buf: bytes,
    source_label: str = "uploaded.sl2",
    decrypt_fn: Callable[[bytes], bytes] | None = None,
) -> dict[str, Any]:
    """Parse an AC60000.sl2 byte buffer without modifying anything."""
    try:
        pt, md5_ok = _extract_user_data0(buf, decrypt_fn=decrypt_fn)
        return _parse_decrypted_user_data0(pt, md5_ok, source_label)
    except struct.error as exc:
        raise ValueError("Corrupted or malformed AC6 save data.") from exc


def _parse_decrypted_user_data0(pt: bytes, md5_ok: bool, source_label: str) -> dict[str, Any]:
    gdm = _find_section(pt, "GameDataMan", start=4)
    if gdm is None:
        raise ValueError("GameDataMan section not found in USER_DATA000.")

    equip_data = _find_section(gdm, "EquipData")
    if equip_data is None or len(equip_data) < EQ_INVENTORY_OFFSET + 16:
        raise ValueError("Valid EquipData section not found in save file.")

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

    raw_slots_avail = (len(equip_data) - EQ_INVENTORY_OFFSET) // 16
    max_slots = min(EQ_INVENTORY_MAX_SLOTS, raw_slots_avail)
    occupied_slots = 0
    for i in range(max_slots):
        off = EQ_INVENTORY_OFFSET + i * 16
        tag, raw_id, qty, order = struct.unpack_from("<IIII", equip_data, off)
        if tag == 0xFFFFFFFF and raw_id == 0xFFFFFFFF:
            continue
        if qty == 0 and order == 0:
            continue
        occupied_slots += 1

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

    # Decode OS Tuning section (OsReinforce)
    os_status, os_message, os_tuning = parse_os_reinforce(_find_section(gdm, "OsReinforce"))
    if os_status == "parsed" and os_tuning and os_tuning.get("expansions"):
        owned["expansion"].update(os_tuning["expansions"])

    # Sanity-check AP against PlayerBasicInfo if available
    pbi = _find_section(gdm, "PlayerBasicInfo")
    save_ap = None
    if pbi and len(pbi) >= 0x10:
        save_ap = struct.unpack_from("<I", pbi, 0x08)[0]

    # Always allow "(NOTHING)" in weapon/expansion slots conceptually (handled by optimizer)
    owned_sorted = {k: sorted(v) for k, v in owned.items()}
    unique_count = len({n for k, vs in owned_sorted.items() for n in vs})

    m_flags, m_achieve = parse_mission_sections(pt)
    mission_progress = infer_mission_progress(m_flags, m_achieve, owned_sorted)
    raw_arena_cleared = parse_arena_section(pt)
    arena_progress = infer_arena_progress(raw_arena_cleared)

    inventory_truncated = False
    for i in range(EQ_INVENTORY_MAX_SLOTS, raw_slots_avail):
        off = EQ_INVENTORY_OFFSET + i * 16
        tag, raw_id, qty, order = struct.unpack_from("<IIII", equip_data, off)
        if tag == 0xFFFFFFFF and raw_id == 0xFFFFFFFF:
            continue
        if qty == 0 and order == 0:
            continue
        inventory_truncated = True
        break

    warnings: list[str] = []
    if not md5_ok:
        warnings.append("Warning: USER_DATA000 MD5 checksum mismatch.")
    if occupied_slots >= EQ_INVENTORY_MAX_SLOTS or inventory_truncated:
        warnings.append(
            f"Warning: Save inventory reached the {EQ_INVENTORY_MAX_SLOTS}-slot scan limit; later parts may be omitted."
        )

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
        "os_tuning": os_tuning,
        "mission_progress": mission_progress,
        "arena_progress": arena_progress,
        "warnings": warnings,
    }


def parse_mission_sections(pt: bytes) -> tuple[dict[int, int], dict[int, int]]:
    """Safely parse MissionFlag and MissionAchieve sections from USER_DATA000."""
    mission_flags: dict[int, int] = {}
    mflag = _find_section(pt, "MissionFlag", start=4)
    if mflag and len(mflag) >= 16:
        for off in range(8, len(mflag) - 7, 8):
            mid, state = struct.unpack_from("<II", mflag, off)
            if mid == 0:
                break
            mission_flags[mid] = state

    mission_achieve: dict[int, int] = {}
    mach = _find_section(pt, "MissionAchieve", start=4)
    if mach and len(mach) >= 4:
        pos = 0
        while pos + 4 <= len(mach):
            count = struct.unpack_from("<I", mach, pos)[0]
            pos += 4
            if count == 0:
                continue
            if count > 512:
                break
            avail = min(count, (len(mach) - pos) // 5)
            for _ in range(avail):
                mid, rank = struct.unpack_from("<IB", mach, pos)
                pos += 5
                if mid != 0:
                    mission_achieve[mid] = rank
            if avail < count:
                break
    return mission_flags, mission_achieve


def parse_arena_section(pt: bytes) -> list[int]:
    """Safely parse the NpcArena section (<I count, then count x <I cleared ArenaParam IDs)."""
    sec = _find_section(pt, "NpcArena", start=4)
    if sec is None or len(sec) < 4:
        return []
    count = struct.unpack_from("<I", sec, 0)[0]
    if count == 0 or count > 512:
        return []
    avail = min(count, (len(sec) - 4) // 4)
    if avail <= 0:
        return []
    return list(struct.unpack_from(f"<{avail}I", sec, 4))


def infer_arena_progress(cleared_arena_ids: list[int], is_demo: bool = False) -> dict[str, Any]:
    """Compute cleared counts and next recommended Arena duel from NpcArena raw IDs."""
    cleared_set = set(cleared_arena_ids)
    records = [a for a in ARENA_LIST if a["category"] == "records"]
    analysis = [a for a in ARENA_LIST if a["category"] == "analysis"]
    cleared_entries = [a for a in ARENA_LIST if a["arena_id"] in cleared_set]
    cleared_ids = [a["id"] for a in cleared_entries]
    cleared_raw = [a["arena_id"] for a in cleared_entries]
    records_cleared = sum(1 for a in records if a["arena_id"] in cleared_set)
    analysis_cleared = sum(1 for a in analysis if a["arena_id"] in cleared_set)
    uncleared = [a for a in ARENA_LIST if a["arena_id"] not in cleared_set]
    all_cleared = len(uncleared) == 0
    rec = uncleared[0] if uncleared else ARENA_LIST[-1]

    candidates: list[str] = []
    for a in (uncleared[:4] if uncleared else ARENA_LIST[-4:]):
        if a["id"] not in candidates:
            candidates.append(a["id"])
    if len(candidates) < 4:
        for a in reversed(ARENA_LIST):
            if a["id"] not in candidates:
                candidates.append(a["id"])
            if len(candidates) >= 4:
                break

    if is_demo:
        detection_mode = "demo"
        note = "Demo/Sandbox mode — select any Arena opponent below."
    elif cleared_entries:
        detection_mode = "save_flags"
        note = (
            f"All {len(ARENA_LIST)} Arena fights cleared in AC60000.sl2!"
            if all_cleared
            else f"Detected {records_cleared}/{len(records)} Records & {analysis_cleared}/{len(analysis)} Analysis cleared."
        )
    else:
        detection_mode = "missing"
        note = "No cleared Arena fights detected in save yet — starting from Rank 29/F."

    return {
        "detection_mode": detection_mode,
        "cleared_arena_ids": cleared_ids,
        "cleared_raw_ids": cleared_raw,
        "records_cleared": records_cleared,
        "records_total": len(records),
        "analysis_cleared": analysis_cleared,
        "analysis_total": len(analysis),
        "all_cleared": all_cleared,
        "recommended_arena_id": rec["id"],
        "candidate_arena_ids": candidates[:4],
        "note": note,
    }


def _infer_chapter_from_inventory(owned: dict[str, list[str]]) -> tuple[int, bool, int]:
    owned_all = {p for ps in owned.values() for p in ps}
    # Starter / Chapter 1 training parts should not escalate chapter inference
    starter_ignore = {"HI-32: BU-TT/A", "HC-2000 FINDER EYE", "RF-024 TURNER", "ALULA/21E"}
    part_meta = {p["Name"]: p for items in CATALOG.by_kind.values() for p in items}
    part_earliest_ch: dict[str, int] = {}
    for m in MISSIONS_LIST:
        if m.get("ng_cycle") != "NG":
            continue
        for c in m.get("clue_parts") or []:
            if c in starter_ignore:
                continue
            pm = part_meta.get(c)
            uch = pm.get("UnlockChapter") if pm else None
            # Loghunt rewards without a chapter lock (e.g. NEBULA) can be unlocked before the mission they clue
            if not isinstance(uch, int) and pm and pm.get("UnlockSource") == "reward_or_loghunt":
                continue
            clue_ch = min(m["chapter"], uch) if isinstance(uch, int) else m["chapter"]
            if c not in part_earliest_ch or clue_ch < part_earliest_ch[c]:
                part_earliest_ch[c] = clue_ch

    highest_clue_ch = 0
    for part, ch in part_earliest_ch.items():
        if part in owned_all and ch > highest_clue_ch:
            highest_clue_ch = ch

    unique_count = len(owned_all)
    if unique_count >= 135:
        count_ch = 5
    elif unique_count >= 90:
        count_ch = 4
    elif unique_count >= 60:
        count_ch = 3
    elif unique_count >= 48:
        count_ch = 2
    else:
        count_ch = 1

    has_clues = highest_clue_ch > 0
    inferred_ch = max(highest_clue_ch, count_ch) if has_clues else count_ch
    return inferred_ch, has_clues, highest_clue_ch


_CYCLE_RANK: dict[str, int] = {"NG": 0, "NG+": 1, "NG++": 2}
_NG_ENDING_IDS: tuple[str, str] = (
    "ch5_shut_down_the_closure_satellite",
    "ch5_bring_down_the_xylem",
)


def _append_branch_candidates(
    candidates: list[str],
    rec: dict[str, Any],
    max_cycle_rank: int,
) -> None:
    """Append same-branch_group missions unlocked at or below max_cycle_rank."""
    bg = rec.get("branch_group")
    if not bg:
        return
    for m in MISSIONS_LIST:
        if (
            m.get("branch_group") == bg
            and _CYCLE_RANK.get(m["ng_cycle"], 0) <= max_cycle_rank
            and m["id"] not in candidates
        ):
            candidates.append(m["id"])


# Verified on real AC60000.sl2 + Replay Mission UI: 0=D, 1=C, 2=B, 3=A; 4=S inferred linearly; 0xFF=no rank
_RANK_LABELS: dict[int, str] = {0: "D", 1: "C", 2: "B", 3: "A", 4: "S"}


def infer_mission_progress(
    mission_flags: dict[int, int],
    mission_achieve: dict[int, int],
    owned: dict[str, list[str]],
) -> dict[str, Any]:
    """Infer current/next campaign mission from save flags with inventory fallback."""
    cleared_list: list[dict[str, Any]] = []
    open_list: list[dict[str, Any]] = []
    seen_cleared: set[str] = set()
    seen_open: set[str] = set()
    mission_ranks: dict[str, str] = {}

    for m in MISSIONS_LIST:
        mids = m.get("save_mission_ids") or []
        if not mids:
            continue
        best_val = -1
        for mid in mids:
            rv = mission_achieve.get(mid)
            if rv is not None and rv in _RANK_LABELS and rv > best_val:
                best_val = rv
        if best_val >= 0:
            mission_ranks[m["id"]] = _RANK_LABELS[best_val]
        is_cleared = any(
            (mid in mission_achieve and mission_achieve[mid] != 0xFF)
            or (mission_flags.get(mid, 0) & ~1 != 0)
            for mid in mids
        )
        # Flag bit 0 alone (state=1) marks an unlocked/viewed mission, not cleared until MissionAchieve or higher bits are set
        is_open = any((mid in mission_flags and mission_flags[mid] in (0, 1)) for mid in mids) and not is_cleared
        if is_cleared and m["id"] not in seen_cleared:
            cleared_list.append(m)
            seen_cleared.add(m["id"])
        elif is_open and m["id"] not in seen_open:
            open_list.append(m)
            seen_open.add(m["id"])

    inferred_ch, has_clues, highest_clue_ch = _infer_chapter_from_inventory(owned)
    cleared_ids = [m["id"] for m in sorted(cleared_list, key=lambda x: x["order"])]
    cleared_id_set = set(cleared_ids)

    # Use Tier 1 save_flags when flags match inventory chapter, or when NG+ / NG Ch.5 completion is present
    max_cleared_ch = max((m["chapter"] for m in cleared_list), default=0)
    max_open_ch = max((m["chapter"] for m in open_list), default=0)
    has_ngp_flags = any(m["ng_cycle"] != "NG" for m in cleared_list) or any(m["ng_cycle"] != "NG" for m in open_list)
    has_ngpp_flags = any(m["ng_cycle"] == "NG++" for m in cleared_list) or any(m["ng_cycle"] == "NG++" for m in open_list)
    has_ng_ch5_cleared = any(m["ng_cycle"] == "NG" and m["chapter"] == 5 for m in cleared_list)
    if has_ngpp_flags or all(eid in cleared_id_set for eid in _NG_ENDING_IDS):
        max_cycle_rank = 2
    elif has_ngp_flags or has_ng_ch5_cleared:
        max_cycle_rank = 1
    else:
        max_cycle_rank = 0
    clues_match_open = has_clues and highest_clue_ch <= max_open_ch
    open_matches_inv = bool(open_list) and (inferred_ch <= max_open_ch or has_ngp_flags or has_ng_ch5_cleared or clues_match_open)
    cleared_matches_inv = bool(cleared_list) and not open_list and (inferred_ch <= max_cleared_ch or has_ngp_flags)
    if open_matches_inv or cleared_matches_inv:
        open_sorted = sorted(open_list, key=lambda x: (-_CYCLE_RANK.get(x["ng_cycle"], 0), x["order"]))
        cleared_sorted = sorted(cleared_list, key=lambda x: (_CYCLE_RANK.get(x["ng_cycle"], 0), x["order"]))
        if open_sorted:
            rec = open_sorted[0]
        else:
            last_cleared = cleared_sorted[-1]
            target_cycle = last_cleared["ng_cycle"]
            same_cycle_after = [
                m for m in MISSIONS_LIST
                if m["ng_cycle"] == target_cycle and m["order"] > last_cleared["order"]
            ]
            rec = same_cycle_after[0] if same_cycle_after else last_cleared

        candidates: list[str] = []
        for m in [rec, *open_sorted]:
            if m["id"] not in candidates:
                candidates.append(m["id"])
        _append_branch_candidates(candidates, rec, max(max_cycle_rank, _CYCLE_RANK.get(rec["ng_cycle"], 0)))
        for m in MISSIONS_LIST:
            if m["ng_cycle"] == rec["ng_cycle"] and m["order"] >= rec["order"] and m["id"] not in candidates:
                candidates.append(m["id"])
            if len(candidates) >= 4:
                break

        return {
            "detection_mode": "save_flags",
            "confidence": "high",
            "recommended_mission_id": rec["id"],
            "candidate_mission_ids": candidates[:4],
            "cleared_mission_ids": cleared_ids,
            "mission_ranks": mission_ranks,
            "s_ranked_mission_ids": [mid for mid, r in mission_ranks.items() if r == "S"],
            "inferred_chapter": rec["chapter"],
            "note": f"Detected from AC60000.sl2 progression flags (Chapter {rec['chapter']}).",
        }

    # Tier 2: Inventory-based Chapter & Mission inference
    owned_all = {p for ps in owned.values() for p in ps}
    ch_missions = [m for m in MISSIONS_LIST if m["chapter"] == inferred_ch and m["ng_cycle"] == "NG"]
    if not ch_missions:
        ch_missions = [m for m in MISSIONS_LIST if m["chapter"] == inferred_ch]

    if inferred_ch == 1:
        if len(owned_all) >= 45 or "HI-16: GU-Q1" in owned_all:
            rec_id = "ch1_attack_the_watchpoint"
        elif "DF-HD-08 TIAN-QIANG" in owned_all:
            rec_id = "ch1_operation_wallclimber"
        else:
            rec_id = "ch1_attack_the_dam_complex" if len(owned_all) >= 25 else "ch1_illegal_entry"
    elif inferred_ch == 2:
        rec_id = "ch2_ocean_crossing" if "SONGBIRDS" in owned_all else "ch2_infiltrate_grid_086"
    elif inferred_ch == 3:
        rec_id = "ch3_destroy_the_ice_worm" if "VE-60SNA" in owned_all else "ch3_attack_the_old_spaceport"
    elif inferred_ch == 4:
        if "IA-C01W1: NEBULA" in owned_all or "IA-C01C: EPHEMERA" in owned_all:
            rec_id = "ch4_reach_the_coral_convergence"
        else:
            rec_id = "ch4_intercept_the_redguns"
    else:
        if "IB-C03W1: WLT 011" in owned_all or "IB-C03C: HAL 826" in owned_all:
            rec_id = "ch5_shut_down_the_closure_satellite"
        else:
            rec_id = "ch5_destroy_the_drive_block"

    rec = MISSION_CATALOG.get(rec_id) or ch_missions[-1]
    candidates = [rec["id"]]
    _append_branch_candidates(candidates, rec, 0)
    for m in reversed(ch_missions):
        if m["id"] not in candidates:
            candidates.append(m["id"])
        if len(candidates) >= 4:
            break

    return {
        "detection_mode": "inventory_inferred",
        "confidence": "medium" if has_clues else "low",
        "recommended_mission_id": rec["id"],
        "candidate_mission_ids": candidates[:4],
        "cleared_mission_ids": cleared_ids,
        "mission_ranks": mission_ranks,
        "s_ranked_mission_ids": [mid for mid, r in mission_ranks.items() if r == "S"],
        "inferred_chapter": inferred_ch,
        "note": f"Estimated at Chapter {inferred_ch} from {len(owned_all)} owned parts (you can switch quickly below).",
    }


def parse_save_file(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Save file not found: {p}")
    st = p.stat()
    buf = p.read_bytes()
    result = parse_save_bytes(buf, source_label=str(p))
    result["mtime"] = st.st_mtime
    result["size"] = st.st_size
    return result
