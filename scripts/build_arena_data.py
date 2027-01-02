"""Build data/arena.json from param/ArenaParam.param, param/CharaInitParam.param, and data/id_map.json.

Run from repo root:
    python scripts/build_arena_data.py
"""

from __future__ import annotations

import json
import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.stats import ALL_SLOTS, CATALOG, SLOT_TO_KIND, compute_ac_stats  # noqa: E402

PARAM_DIR = ROOT / "param"
XML_DIR = ROOT / "xml"
DATA_DIR = ROOT / "data"
OUT_PATH = DATA_DIR / "arena.json"

# Verified against param/EquipParamWeapon.param and param/BehaviorParam_PC.param:
#   75000000 -> EXPANSION - ASSAULT ARMOR
#   75010000 -> EXPANSION - PULSE ARMOR
#   75020000 -> EXPANSION - PULSE PROTECTION
#   75030000 -> EXPANSION - TERMINAL ARMOR
EXPANSION_ID_MAP: dict[int, str | None] = {
    -1: None,
    0: None,
    75000000: "ASSAULT ARMOR",
    75010000: "PULSE ARMOR",
    75020000: "PULSE PROTECTION",
    75030000: "TERMINAL ARMOR",
}

# Exact Arena roster metadata mapped to ArenaParam row IDs (100..128 Records, 200..211 Analysis)
ARENA_METADATA: dict[int, tuple[str, str, str]] = {
    # Records (29/F -> 01/S)
    100: ("29/F", '"Invincible" Rummy', "MAD STOMP"),
    101: ("28/F", "Index Dunham", "BURN PICKAXE"),
    102: ("27/F", "G6 Red", "HERMIT"),
    103: ("26/E", "Nosaac", "BITTER PROMISE"),
    104: ("25/E", "V.VI Maeterlinck", "INFECTION"),
    105: ("24/E", "Little Ziyi", "YUE YU"),
    106: ("23/E", "V.VII Swinburne", "GUIDANCE"),
    107: ("22/D", "G3 Wu Huahai", "LI LONG"),
    108: ("21/D", "Ring Freddie", "CANDLE RING"),
    109: ("20/D", "V.V Hawkins", "RECONFIG"),
    110: ("19/D", "G5 Iguazu", "HEAD BRINGER"),
    111: ("18/D", "Rokumonsen", "SHINOBI"),
    112: ("17/C", "G4 Volta", "CANNON HEAD"),
    113: ("16/C", "V.VIII Pater", "DUAL NATURE"),
    114: ("15/C", "Sulla", "ENTANGLE"),
    115: ("14/C", '"Chatty" Stick', "CIRCUS"),
    116: ("13/C", "Middle Flatwell", "TSUBASA"),
    117: ("12/B", "V.III O'Keeffe", "BARREN FLOWER"),
    118: ("11/B", '"Cinder" Carla', "FULL COURSE"),
    119: ("10/B", "Coldcall", "DEADSLED"),
    120: ("09/B", "V.IV Rusty", "STEEL HAZE"),
    121: ("08/A", '"Honest" Brute', "MILK TOOTH"),
    122: ("07/A", "G2 Nile", "DEEP DOWN"),
    123: ("06/A", "V.II Snail", "OPEN FAITH"),
    124: ("05/A", "Chartreuse", "UMBER OX"),
    125: ("04/S", "Thumb Dolmayan", "ASTGHIK"),
    126: ("03/S", "King", "ASTER CROWN"),
    127: ("02/S", "G1 Michigan", "LIGER TAIL"),
    128: ("01/S", "V.I Freud", "LOCKSMITH"),
    # Analysis (NG+ / NG++)
    200: ("α-1", "51-001 K (ALLMIND)", "ANALYSIS α-1"),
    201: ("α-2", "51-011 AL (ALLMIND)", "TRAINER"),
    202: ("α-3", "51-012 AL (ALLMIND)", "TESTER"),
    203: ("β-1", "51-002 K (ALLMIND)", "MIND BETA"),
    204: ("β-2", "51-013 BE (ALLMIND)", "CORPORATION"),
    205: ("β-3", "51-014 BE (ALLMIND)", "RUBICONIAN"),
    206: ("γ-1", "51-003 K (ALLMIND)", "MIND GAMMA"),
    207: ("γ-2", "51-015 GA (ALLMIND)", "INSTITUTE"),
    208: ("γ-3", "51-016 GA (ALLMIND)", "NIGHTFALL"),
    209: ("δ-1", "V.IV Rusty (Analysis)", "STEEL HAZE ORTUS"),
    210: ("δ-2", "IB-C03 (Analysis)", "HAL 826"),
    211: ("δ-3", "Ayre (Analysis)", "ECHO"),
}

# Curated overrides ONLY for rows where param/CharaInitParam.param is empty (-1),
# contains generic VIENTO+Vvc-770LB placeholders, duplicates another ranker,
# or has an unmapped NPC weapon ID (5006600 on arena_id=109).
CURATED_LOADOUT_OVERRIDES: dict[int, dict[str, str | None]] = {
    101: {  # Index Dunham — BURN PICKAXE (CharaInitParam had VIENTO placeholder)
        "rightArm": "DF-BA-06 XUAN-GE",
        "leftArm": "LR-036 CURTIS",
        "rightBack": "BML-G1/P20MLT-04",
        "leftBack": "BML-G1/P31DUO-02",
        "head": "AH-J-124 BASHO",
        "core": "AC-J-120 BASHO",
        "arms": "AA-J-123 BASHO",
        "legs": "AL-J-121 BASHO",
        "booster": "BST-G1/P10",
        "fcs": "FCS-G2/P05",
        "generator": "AG-J-098 JOSO",
        "expansion": "ASSAULT ARMOR",
    },
    102: {  # G6 Red — HERMIT (CharaInitParam had ALBA+VIENTO placeholder)
        "rightArm": "RF-024 TURNER",
        "leftArm": "DF-BA-06 XUAN-GE",
        "rightBack": "BML-G1/P20MLT-04",
        "leftBack": "BML-G1/P31DUO-02",
        "head": "HD-011 MELANDER",
        "core": "BD-011 MELANDER",
        "arms": "AR-011 MELANDER",
        "legs": "LG-011 MELANDER",
        "booster": "BST-G2/P04",
        "fcs": "FCS-G2/P05",
        "generator": "DF-GN-02 LING-TAI",
        "expansion": "ASSAULT ARMOR",
    },
    105: {  # Little Ziyi — YUE YU (CharaInitParam had BASHO+VIENTO placeholder)
        "rightArm": "DF-BA-06 XUAN-GE",
        "leftArm": "DF-BA-06 XUAN-GE",
        "rightBack": "BML-G1/P20MLT-04",
        "leftBack": "BML-G1/P01VTC-04",
        "head": "AH-J-124 BASHO",
        "core": "AC-J-120 BASHO",
        "arms": "AA-J-123 BASHO",
        "legs": "AL-J-121 BASHO",
        "booster": "BST-G2/P04",
        "fcs": "FCS-G2/P05",
        "generator": "DF-GN-06 MING-TANG",
        "expansion": "ASSAULT ARMOR",
    },
    106: {  # V.VII Swinburne — GUIDANCE (CharaInitParam had ALBA+VIENTO placeholder)
        "rightArm": "VP-66LR",
        "leftArm": "VP-67EB",
        "rightBack": "BML-G2/P03MLT-06",
        "leftBack": "VP-61PS",
        "head": "VP-44S",
        "core": "VP-40S",
        "arms": "VP-46S",
        "legs": "VP-422",
        "booster": "FLUEGEL/21Z",
        "fcs": "FCS-G2/P05",
        "generator": "VP-20C",
        "expansion": "ASSAULT ARMOR",
    },
    108: {  # Ring Freddie — CANDLE RING (CharaInitParam had empty backs)
        "rightArm": "DF-BA-06 XUAN-GE",
        "leftArm": "MA-J-200 RANSETSU-RF",
        "rightBack": "BML-G1/P20MLT-04",
        "leftBack": "BML-G1/P31DUO-02",
        "head": "EL-TH-10 FIRMEZA",
        "core": "EL-TC-10 FIRMEZA",
        "arms": "EL-TA-10 FIRMEZA",
        "legs": "EL-TL-11 FORTALEZA",
        "booster": None,
        "fcs": "FC-006 ABBOT",
        "generator": "AG-E-013 YABA",
        "expansion": "ASSAULT ARMOR",
    },
    109: {  # V.V Hawkins — RECONFIG (CharaInitParam leftArm=5006600 unmapped NPC ID)
        "rightArm": "VP-66EG",
        "leftArm": "VP-67EB",
        "rightBack": "BML-G3/P05ACT-02",
        "leftBack": "VP-61PS",
        "head": "VP-44S",
        "core": "VP-40S",
        "arms": "VP-46S",
        "legs": "VP-422",
        "booster": "FLUEGEL/21Z",
        "fcs": "FCS-G1/P01",
        "generator": "VP-20C",
        "expansion": "ASSAULT ARMOR",
    },
    114: {  # Sulla — ENTANGLE (CharaInitParam only had JVLN ALPHA)
        "rightArm": "44-141 JVLN ALPHA",
        "leftArm": "VP-66LS",
        "rightBack": "BML-G1/P03VTC-08",
        "leftBack": "BML-G2/P03MLT-06",
        "head": "20-082 MIND BETA",
        "core": "07-061 MIND ALPHA",
        "arms": "04-101 MIND ALPHA",
        "legs": "06-042 MIND BETA",
        "booster": "BUERZEL/21D",
        "fcs": "FCS-G2/P10SLT",
        "generator": "VP-20S",
        "expansion": "ASSAULT ARMOR",
    },
    116: {  # Middle Flatwell — TSUBASA (CharaInitParam had VIENTO+empty backs placeholder)
        "rightArm": "MA-E-210 ETSUJIN",
        "leftArm": "MA-J-200 RANSETSU-RF",
        "rightBack": "BML-G2/P03MLT-06",
        "leftBack": "BML-G2/P08DUO-03",
        "head": "EL-TH-10 FIRMEZA",
        "core": "EL-TC-10 FIRMEZA",
        "arms": "EL-TA-10 FIRMEZA",
        "legs": "EL-TL-10 FIRMEZA",
        "booster": "ALULA/21E",
        "fcs": "FC-006 ABBOT",
        "generator": "AG-E-013 YABA",
        "expansion": "ASSAULT ARMOR",
    },
    117: {  # V.III O'Keeffe — BARREN FLOWER (CharaInitParam had ALBA+VIENTO placeholder)
        "rightArm": "MA-J-200 RANSETSU-RF",
        "leftArm": "VP-66LH",
        "rightBack": "BML-G2/P03MLT-06",
        "leftBack": "VP-60LCS",
        "head": "VP-44D",
        "core": "VP-40S",
        "arms": "VP-46D",
        "legs": "VP-424",
        "booster": "FLUEGEL/21Z",
        "fcs": "FC-008 TALBOT",
        "generator": "VP-20D",
        "expansion": "ASSAULT ARMOR",
    },
    122: {  # G2 Nile — DEEP DOWN (CharaInitParam had ALBA+VIENTO placeholder)
        "rightArm": "LR-036 CURTIS",
        "leftArm": "DF-BA-06 XUAN-GE",
        "rightBack": "BML-G2/P03MLT-06",
        "leftBack": "SONGBIRDS",
        "head": "HD-033M VERRILL",
        "core": "BD-011 MELANDER",
        "arms": "DF-AR-08 TIAN-QIANG",
        "legs": "DF-LG-08 TIAN-QIANG",
        "booster": "BST-G2/P04",
        "fcs": "FC-006 ABBOT",
        "generator": "DF-GN-06 MING-TANG",
        "expansion": "ASSAULT ARMOR",
    },
    124: {  # Chartreuse — UMBER OX (CharaInitParam had ALBA+VIENTO placeholder)
        "rightArm": "DF-GA-08 HU-BEN",
        "leftArm": "DF-GR-07 GOU-CHEN",
        "rightBack": "VE-60LCA",
        "leftBack": "SONGBIRDS",
        "head": "VE-44A",
        "core": "VE-40A",
        "arms": "VE-46A",
        "legs": "LG-022T BORNEMISSZA",
        "booster": None,
        "fcs": "FC-008 TALBOT",
        "generator": "VP-20D",
        "expansion": "ASSAULT ARMOR",
    },
    125: {  # Thumb Dolmayan — ASTGHIK (CharaInitParam had BASHO+VIENTO placeholder)
        "rightArm": "MA-J-200 RANSETSU-RF",
        "leftArm": "WB-0010 DOUBLE TROUBLE",
        "rightBack": "BML-G2/P03MLT-06",
        "leftBack": "BML-G1/P03VTC-08",
        "head": "AH-J-124 BASHO",
        "core": "AC-J-120 BASHO",
        "arms": "AA-J-123 BASHO",
        "legs": "AL-J-121 BASHO",
        "booster": "FLUEGEL/21Z",
        "fcs": "FC-006 ABBOT",
        "generator": "AG-T-005 HOKUSHI",
        "expansion": "ASSAULT ARMOR",
    },
    126: {  # King — ASTER CROWN (CharaInitParam had ALBA+VIENTO placeholder)
        "rightArm": "LR-037 HARRIS",
        "leftArm": "RF-025 SCUDDER",
        "rightBack": "EARSHOT",
        "leftBack": "VP-61PS",
        "head": "HC-3000 WRECKER",
        "core": "BD-011 MELANDER",
        "arms": "VP-46S",
        "legs": "VE-42A",
        "booster": "FLUEGEL/21Z",
        "fcs": "VE-21A",
        "generator": "VP-20D",
        "expansion": "ASSAULT ARMOR",
    },
    200: {  # Analysis α-1 (CharaInitParam had EPHEMERA+VIENTO empty backs)
        "rightArm": "IA-C01W1: NEBULA",
        "leftArm": "Vvc-770LB",
        "rightBack": "BML-G2/P03MLT-06",
        "leftBack": "Vvc-70VPM",
        "head": "IA-C01H: EPHEMERA",
        "core": "IA-C01C: EPHEMERA",
        "arms": "IA-C01A: EPHEMERA",
        "legs": "IA-C01L: EPHEMERA",
        "booster": "BUERZEL/21D",
        "fcs": "FCS-G2/P10SLT",
        "generator": "VP-20S",
        "expansion": "ASSAULT ARMOR",
    },
    201: {  # Analysis α-2 — TRAINER (CharaInitParam all -1)
        "rightArm": "RF-024 TURNER",
        "leftArm": "HI-32: BU-TT/A",
        "rightBack": "BML-G1/P20MLT-04",
        "leftBack": "SI-24: SU-Q5",
        "head": "HD-011 MELANDER",
        "core": "BD-011 MELANDER",
        "arms": "AR-011 MELANDER",
        "legs": "LG-011 MELANDER",
        "booster": "BST-G2/P04",
        "fcs": "FCS-G2/P05",
        "generator": "DF-GN-02 LING-TAI",
        "expansion": "PULSE ARMOR",
    },
    202: {  # Analysis α-3 — TESTER (CharaInitParam all -1)
        "rightArm": "RF-024 TURNER",
        "leftArm": "DF-BA-06 XUAN-GE",
        "rightBack": "BML-G1/P20MLT-04",
        "leftBack": "BML-G1/P31DUO-02",
        "head": "HD-011 MELANDER",
        "core": "BD-011 MELANDER",
        "arms": "AR-011 MELANDER",
        "legs": "LG-011 MELANDER",
        "booster": "BST-G2/P04",
        "fcs": "FCS-G1/P01",
        "generator": "AG-J-098 JOSO",
        "expansion": "PULSE ARMOR",
    },
    203: {  # Analysis β-1 — MIND BETA (CharaInitParam duplicated MIND GAMMA 206)
        "rightArm": "VP-66LR",
        "leftArm": "HI-32: BU-TT/A",
        "rightBack": "Vvc-703PM",
        "leftBack": "BML-G2/P03MLT-06",
        "head": "20-082 MIND BETA",
        "core": "07-061 MIND ALPHA",
        "arms": "04-101 MIND ALPHA",
        "legs": "06-042 MIND BETA",
        "booster": "FLUEGEL/21Z",
        "fcs": "FC-008 TALBOT",
        "generator": "VP-20C",
        "expansion": "ASSAULT ARMOR",
    },
    204: {  # Analysis β-2 — CORPORATION (CharaInitParam had ALBA+VIENTO placeholder)
        "rightArm": "VP-66LR",
        "leftArm": "RF-025 SCUDDER",
        "rightBack": "VP-60LCS",
        "leftBack": "BML-G2/P03MLT-06",
        "head": "VP-44D",
        "core": "BD-011 MELANDER",
        "arms": "DF-AR-08 TIAN-QIANG",
        "legs": "VP-424",
        "booster": "FLUEGEL/21Z",
        "fcs": "FC-008 TALBOT",
        "generator": "VP-20C",
        "expansion": "ASSAULT ARMOR",
    },
    205: {  # Analysis β-3 — RUBICONIAN (CharaInitParam duplicated Rummy 100)
        "rightArm": "DF-BA-06 XUAN-GE",
        "leftArm": "WB-0000 BAD COOK",
        "rightBack": "BML-G1/P07VTC-12",
        "leftBack": "BML-G2/P08DUO-03",
        "head": "AH-J-124 BASHO",
        "core": "EL-TC-10 FIRMEZA",
        "arms": "AC-3000 WRECKER",
        "legs": "2C-3000 WRECKER",
        "booster": "BST-G2/P04",
        "fcs": "FC-006 ABBOT",
        "generator": "DF-GN-06 MING-TANG",
        "expansion": "PULSE ARMOR",
    },
    211: {  # Analysis δ-3 — ECHO (CharaInitParam had EPHEMERA+VIENTO empty backs)
        "rightArm": "IA-C01W1: NEBULA",
        "leftArm": "Vvc-770LB",
        "rightBack": "IB-C03W3: NGI 006",
        "leftBack": "IA-C01W3: AURORA",
        "head": "IA-C01H: EPHEMERA",
        "core": "IA-C01C: EPHEMERA",
        "arms": "IA-C01A: EPHEMERA",
        "legs": "IA-C01L: EPHEMERA",
        "booster": "ALULA/21E",
        "fcs": "FC-008 TALBOT",
        "generator": "IB-C03G: NGI 000",
        "expansion": "ASSAULT ARMOR",
    },
}


def parse_paramdef_layout(xml_path: Path) -> list[tuple[str, str, int, int, int]]:
    root = ET.parse(xml_path).getroot()
    off = bit_off = bit_type_sz = 0
    fields: list[tuple[str, str, int, int, int]] = []
    sizes = {"s8": 1, "u8": 1, "dummy8": 1, "s16": 2, "u16": 2, "s32": 4, "u32": 4, "f32": 4, "s64": 8, "u64": 8}
    for f in root.findall("./Fields/Field"):
        d = f.attrib["Def"].split("=")[0].strip()
        m = re.match(r"^(\w+)\s+(\w+)(?:\[(\d+)\])?(?::(\d+))?$", d)
        if not m:
            continue
        t, name, arr, bits = m.group(1), m.group(2), m.group(3), m.group(4)
        sz = sizes[t]
        if bits:
            b = int(bits)
            if bit_off > 0 and (bit_type_sz != sz or bit_off + b > sz * 8):
                off += bit_type_sz
                bit_off = 0
            fields.append((name, t, off, bit_off, b))
            bit_type_sz = sz
            bit_off += b
            if bit_off >= sz * 8:
                off += sz
                bit_off = 0
                bit_type_sz = 0
        else:
            if bit_off > 0:
                off += bit_type_sz
                bit_off = 0
                bit_type_sz = 0
            count = int(arr) if arr else 1
            fields.append((name, t, off, count, 0))
            off += sz * count
    return fields


def read_param(path: Path) -> tuple[bytes, list[tuple[int, int, int]]]:
    b = path.read_bytes()
    row_count = struct.unpack_from("<H", b, 0x0A)[0]
    rows = [struct.unpack_from("<QQQ", b, 0x40 + i * 24) for i in range(row_count)]
    return b, rows


def decode_row(b: bytes, doff: int, fields: list[tuple[str, str, int, int, int]]) -> dict[str, Any]:
    fmts = {"s8": "<b", "u8": "<B", "s16": "<h", "u16": "<H", "s32": "<i", "u32": "<I", "f32": "<f", "s64": "<q", "u64": "<Q"}
    vals: dict[str, Any] = {}
    for name, t, off, cnt, bits in fields:
        if t == "dummy8":
            continue
        if bits:
            raw = struct.unpack_from(fmts[t], b, doff + off)[0]
            vals[name] = (raw >> cnt) & ((1 << bits) - 1)
        elif cnt == 1:
            vals[name] = struct.unpack_from(fmts[t], b, doff + off)[0]
    return vals


def _loadout_from_chara(cv: dict[str, Any], all_ids: dict[int, str]) -> dict[str, str | None]:
    def map_id(raw: int) -> str | None:
        if raw in (-1, 0, 299100, 299300):
            return None
        return all_ids.get(raw)

    legs_name = map_id(cv["equip_Leg"])
    is_tank = False
    if legs_name:
        leg_obj = CATALOG.by_kind_name.get(("Legs", legs_name))
        is_tank = bool(leg_obj and leg_obj.get("LegType") == "Tank")
    return {
        "rightArm": map_id(cv["equip_Wep_Right"]),
        "leftArm": map_id(cv["equip_Wep_Left"]),
        "rightBack": map_id(cv["equip_Bolt"]),
        "leftBack": map_id(cv["equip_Arrow"]),
        "head": map_id(cv["equip_Helm"]),
        "core": map_id(cv["equip_Armer"]),
        "arms": map_id(cv["equip_Gaunt"]),
        "legs": legs_name,
        "booster": None if is_tank else map_id(cv["equip_Booster_Main"]),
        "fcs": map_id(cv["equip_Fcs"]),
        "generator": map_id(cv["equip_Generator"]),
        "expansion": EXPANSION_ID_MAP.get(cv["equip_AssaultDrive"]),
    }


def _derive_profile(loadout: dict[str, str | None], st: dict[str, Any]) -> tuple[dict[str, Any], list[str], str, dict[str, int], list[str], str]:
    dmg_weights = {"kinetic": 0.0, "energy": 0.0, "explosive": 0.0}
    for slot in ("rightArm", "leftArm", "rightBack", "leftBack"):
        pname = loadout.get(slot)
        if not pname or pname == "(NOTHING)":
            continue
        u = CATALOG.get("Unit", pname)
        if u.get("_is_shield"):
            continue
        at = (u.get("_atk_type") or "").lower()
        w = max(100.0, float(u.get("_dps") or 0.0))
        if at in dmg_weights:
            dmg_weights[at] += w
        elif at == "coral":
            dmg_weights["energy"] += w * 0.5
            dmg_weights["kinetic"] += w * 0.25
            dmg_weights["explosive"] += w * 0.25

    dw_sum = sum(dmg_weights.values())
    if dw_sum <= 0.0:
        defense_bias = {"kinetic": 0.34, "energy": 0.33, "explosive": 0.33}
    else:
        k = round(dmg_weights["kinetic"] / dw_sum, 2)
        e = round(dmg_weights["energy"] / dw_sum, 2)
        x = round(max(0.0, 1.0 - k - e), 2)
        defense_bias = {"kinetic": k, "energy": e, "explosive": x}

    ek, ee, ex = float(st["effectiveAPKinetic"]), float(st["effectiveAPEnergy"]), float(st["effectiveAPExplosive"])
    avg_eap = (ek + ee + ex) / 3.0
    weakness = {
        "kinetic": round(max(-0.25, min(0.25, (avg_eap - ek) / avg_eap)), 3),
        "energy": round(max(-0.25, min(0.25, (avg_eap - ee) / avg_eap)), 3),
        "explosive": round(max(-0.25, min(0.25, (avg_eap - ex) / avg_eap)), 3),
    }
    weakest = min(("Kinetic", ek), ("Energy", ee), ("Explosive", ex), key=lambda pair: pair[1])[0]

    threats: list[str] = []
    has_shield = st.get("shieldCount", 0) >= 1
    has_pa = loadout.get("expansion") in ("PULSE ARMOR", "PULSE PROTECTION")
    if has_shield:
        threats.append("has_shield")
    if has_pa:
        threats.append("has_pulse_armor")
    if st["legType"] == "Tank":
        threats.append("is_tank")
    elif st["legType"] == "Tetrapod":
        threats.append("is_tetra")
    if st["legType"] != "Tank" and (st["legType"] in ("Reverse-Joint", "Tetrapod") or st["boostSpeed"] >= 355.0):
        threats.append("is_aerial")
    if st.get("meleeCount", 0) >= 1 and st.get("primaryRangeBand") in ("melee", "close"):
        threats.append("is_melee_rush")
    if st.get("primaryRangeBand") == "close":
        threats.append("is_close_range")
    if st.get("primaryRangeBand") == "missile":
        threats.append("is_missile_kite")
    if st.get("energyWeaponRatio", st.get("enWeaponRatio", 0.0)) >= 0.45:
        threats.append("is_energy_heavy")

    shield_break_bonus = 0.10 if has_shield else (0.06 if has_pa else 0.0)
    vertical_bonus = 0.05 if ("is_tetra" in threats or "is_aerial" in threats) else 0.0
    tank_penalty = 0.06 if ("is_aerial" in threats or "is_missile_kite" in threats) else 0.0

    # 1v1 Duel preset & weights (no long-mission ammo/AoE concern)
    if has_shield:
        preset_base = "pve_shield"
        weights = {"ap": 55, "speed": 72, "stagger": 85, "damage": 90, "en": 72, "stability": 60}
        pref_archs = ["pulse_breaker", "melee_rush", "mid_kinetic"]
    elif "is_tank" in threats:
        preset_base = "pve_boss"
        weights = {"ap": 55, "speed": 78, "stagger": 95, "damage": 95, "en": 75, "stability": 55}
        pref_archs = ["melee_rush", "energy_spec", "tetra_artillery"]
    elif "is_melee_rush" in threats:
        preset_base = "pve_boss"
        weights = {"ap": 68, "speed": 74, "stagger": 90, "damage": 90, "en": 68, "stability": 82}
        pref_archs = ["mid_kinetic", "melee_rush", "tank_juggernaut"]
    elif "is_aerial" in threats or "is_missile_kite" in threats:
        preset_base = "pve_boss"
        weights = {"ap": 50, "speed": 85, "stagger": 88, "damage": 90, "en": 80, "stability": 60}
        pref_archs = ["mid_kinetic", "melee_rush", "missile_kite"]
    else:
        preset_base = "pve_boss"
        weights = {"ap": 55, "speed": 75, "stagger": 92, "damage": 92, "en": 70, "stability": 65}
        pref_archs = ["melee_rush", "mid_kinetic", "energy_spec"]

    notes: list[str] = [f"{st['legType']} opponent ({st['ap']} AP, {st['attitudeStability']} Stability), weakest vs {weakest}."]
    if has_shield:
        notes.append("Equips a shield — Pulse / high PA Interference weapons break guard quickly.")
    if has_pa:
        notes.append(f"Runs {loadout.get('expansion')} — burst stagger punish before/after armor activation.")
    if "is_tank" in threats:
        notes.append("Heavy tank chassis — out-maneuver vertically and pressure ACS stagger.")
    elif "is_melee_rush" in threats:
        notes.append("Close-range melee pressure — keep high Stability and quick stagger counters.")
    elif "is_missile_kite" in threats:
        notes.append("Heavy missile pressure — prioritize speed/EN regen to close distance.")
    elif "is_aerial" in threats:
        notes.append("High-mobility/aerial build — reliable tracking and fast QB/vertical boost pay off.")

    score_profile = {
        "ammo_importance": "none",
        "aoe_bonus": 0.0,
        "shield_break_bonus": shield_break_bonus,
        "vertical_bonus": vertical_bonus,
        "tank_penalty": tank_penalty,
        "defense_bias": defense_bias,
        "enemy_en_resist": round(-weakness["energy"], 3),
        "enemy_defense_weakness": weakness,
    }
    return score_profile, threats, preset_base, weights, pref_archs, " ".join(notes)


def build_arena_catalog() -> list[dict[str, Any]]:
    af = parse_paramdef_layout(XML_DIR / "ArenaParam.xml")
    ab, arows = read_param(PARAM_DIR / "ArenaParam.param")
    cf = parse_paramdef_layout(XML_DIR / "CharaInitParam.xml")
    cb, crows = read_param(PARAM_DIR / "CharaInitParam.param")
    cmap = {rid: doff for rid, doff, _ in crows}

    id_map = json.loads((DATA_DIR / "id_map.json").read_text(encoding="utf-8"))
    all_ids = {int(k): v for d in id_map.values() for k, v in d.items()}

    entries: list[dict[str, Any]] = []
    order = 0
    for rid, doff, _ in arows:
        if rid == 0:
            continue
        order += 1
        av = decode_row(ab, doff, af)
        category = "records" if av["category"] == 0 else "analysis"
        rank_number = int(av["rankIconID"]) if category == "records" else int(av["rankIconID"]) - 100
        rank_label, pilot_name, ac_name = ARENA_METADATA[rid]

        if rid in CURATED_LOADOUT_OVERRIDES:
            loadout = dict(CURATED_LOADOUT_OVERRIDES[rid])
            loadout_source = "curated"
        else:
            cv = decode_row(cb, cmap[av["ranker_chrInitParamID"]], cf)
            loadout = _loadout_from_chara(cv, all_ids)
            loadout_source = "param"

        # Validate every slot against data/parts_data.json
        for slot in ALL_SLOTS:
            pname = loadout.get(slot)
            if pname and pname != "(NOTHING)":
                kind = SLOT_TO_KIND[slot]
                if (kind, pname) not in CATALOG.by_kind_name:
                    raise ValueError(f"Arena {rid} slot {slot} references invalid {kind} part: {pname}")
                if kind == "Unit" and not CATALOG.can_fit_slot(CATALOG.get("Unit", pname), slot, weapon_bay=True):
                    raise ValueError(f"Arena {rid} slot {slot} cannot legally equip part: {pname}")

        # Compute full stats even if an NPC AC slightly exceeds player patch-1.09 weight/EN limits
        st = compute_ac_stats(loadout, os_tuning=None)
        weakest = min(
            ("Kinetic", st["effectiveAPKinetic"]),
            ("Energy", st["effectiveAPEnergy"]),
            ("Explosive", st["effectiveAPExplosive"]),
            key=lambda pair: pair[1],
        )[0]
        score_profile, threats, preset_base, weights, pref_archs, tactical_summary = _derive_profile(loadout, st)

        enemy_stats = {
            "ap": st["ap"],
            "attitudeStability": st["attitudeStability"],
            "boostSpeed": st["boostSpeed"],
            "hoverSpeed": st["hoverSpeed"],
            "weightClass": st["weightClass"],
            "totalWeight": st["totalWeight"],
            "legType": st["legType"],
            "effectiveAP": st["effectiveAP"],
            "effectiveAPKinetic": st["effectiveAPKinetic"],
            "effectiveAPEnergy": st["effectiveAPEnergy"],
            "effectiveAPExplosive": st["effectiveAPExplosive"],
            "expansion": st["expansion"] if st["expansion"] != "(NOTHING)" else None,
            "shieldCount": st["shieldCount"],
            "primaryRangeBand": st["primaryRangeBand"],
            "weakestDefense": weakest,
        }

        entries.append({
            "id": f"arena_{rid}",
            "arena_id": int(rid),
            "order": order,
            "category": category,
            "rank_number": rank_number,
            "rank_label": rank_label,
            "pilot_name": pilot_name,
            "ac_name": ac_name,
            "mission_param_id": int(av["missionParamID"]),
            "first_reward_cash": int(av["firstReward_cash"]),
            "rematch_reward_cash": int(av["rematchReward_cash"]),
            "first_reward_os_exp": int(av["firstReward_osExp"]),
            "rematch_reward_os_exp": int(av["rematchReward_osExp"]),
            "is_arena": True,
            "length": "duel",
            "loadout_source": loadout_source,
            "enemy_loadout": loadout,
            "enemy_stats": enemy_stats,
            "threat_flags": threats,
            "preset_base": preset_base,
            "weights": weights,
            "preferred_archetypes": pref_archs,
            "score_profile": score_profile,
            "tactical_summary": tactical_summary,
        })
    return entries


def main() -> None:
    entries = build_arena_catalog()
    OUT_PATH.write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    n_rec = sum(1 for e in entries if e["category"] == "records")
    n_ana = sum(1 for e in entries if e["category"] == "analysis")
    n_param = sum(1 for e in entries if e["loadout_source"] == "param")
    n_cur = sum(1 for e in entries if e["loadout_source"] == "curated")
    print(f"Wrote {len(entries)} Arena fights ({n_rec} records, {n_ana} analysis; param={n_param}, curated={n_cur}) -> {OUT_PATH}")


if __name__ == "__main__":
    main()
