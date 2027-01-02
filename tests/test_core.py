"""Unit & integration tests for AC6 Build Optimizer."""

from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.core_api import DEMO_PRESETS
from backend.optimizer import _build_signature, _generate_weapon_loadouts, optimize_builds
from backend.upgrades import compute_shop_upgrades
from backend.save_parser import discover_save_files, parse_save_bytes, parse_save_file
from backend.stats import CATALOG, analyze_build, compute_ac_stats


class TestCatalogAndStats(unittest.TestCase):
    def test_catalog_counts(self) -> None:
        total = sum(len(v) for v in CATALOG.by_kind.values())
        self.assertEqual(total, 231)
        self.assertEqual(len(CATALOG.by_kind["Legs"]), 25)
        self.assertEqual(len(CATALOG.by_kind["Expansion"]), 4)

    def test_tank_legs_ignore_booster_and_compute_speed(self) -> None:
        build = {
            "rightArm": "SG-027 ZIMMERMAN",
            "leftArm": "SG-027 ZIMMERMAN",
            "rightBack": "VE-60SNA",
            "leftBack": "VE-60SNA",
            "head": "VE-44B",
            "core": "VE-40A",
            "arms": "VE-46A",
            "legs": "LG-022T BORNEMISSZA",
            "booster": "(NOTHING)",
            "fcs": "FC-008 TALBOT",
            "generator": "VE-20C",
            "expansion": "PULSE ARMOR",
        }
        st = compute_ac_stats(build)
        self.assertEqual(st["legType"], "Tank")
        self.assertGreater(st["ap"], 15000)
        self.assertGreater(st["boostSpeed"], 200)
        self.assertTrue(st["valid"])

    def test_en_shortfall_and_overburdened_flags(self) -> None:
        heavy = {
            "rightArm": "DF-GA-08 HU-BEN",
            "leftArm": "VE-66LRB",
            "rightBack": "VE-60LCB",
            "leftBack": "VE-60LCB",
            "head": "KASUAR/44Z",
            "core": "NACHTREIHER/40E",
            "arms": "LAMMERGEIER/46F",
            "legs": "NACHTREIHER/42E",
            "booster": "ALULA/21E",
            "fcs": "IA-C01F: OCELLUS",
            "generator": "AG-J-098 JOSO",
            "expansion": "(NOTHING)",
        }
        st = compute_ac_stats(heavy)
        self.assertTrue(st["overburdened"])
        self.assertTrue(st["armsOverburdened"])
        self.assertTrue(st["enShortfall"])
        self.assertFalse(st["valid"])

    def test_os_tuning_scales_damage_and_effective_ap(self) -> None:
        b = DEMO_PRESETS["midgame"]["equipped"]
        s0 = compute_ac_stats(b, {"kinetic": 0, "direct_hit": 0, "mitigation": 0})
        s1 = compute_ac_stats(b, {"kinetic": 5, "direct_hit": 3, "mitigation": 5})
        self.assertGreater(s1["dps"], s0["dps"])
        self.assertGreater(s1["directDps"], s0["directDps"])
        self.assertAlmostEqual(s1["effectiveAP"] / s0["effectiveAP"], 1.0 / 0.85, delta=0.01)
        # Verify exact AC6 damage-reduction EHP formula: AP / ((2000 - Defense) / 1000)
        expected_k = round(s0["ap"] / ((2000.0 - s0["defKinetic"]) / 1000.0))
        self.assertEqual(s0["effectiveAPKinetic"], expected_k)
        # Assault Boost EN consumption is unscaled by Core BoosterEfficiencyAdj
        self.assertGreater(s0["abENConsumption"], 0)
        self.assertAlmostEqual(s0["maxABDuration"], s0["enCapacity"] / s0["abENConsumption"], delta=0.2)
        # Non-finite values must not crash int()
        s_inf = compute_ac_stats(b, {"kinetic": float("inf")})
        self.assertEqual(s_inf["dps"], s0["dps"])

    def test_missing_booster_for_non_tank_raises(self) -> None:
        b = dict(DEMO_PRESETS["chapter1"]["equipped"])
        b["booster"] = None
        with self.assertRaises(ValueError):
            compute_ac_stats(b)

    def test_en_firearm_spec_excludes_missiles_and_orbits(self) -> None:
        base = dict(DEMO_PRESETS["full"]["equipped"])
        base["rightBack"] = "Vvc-70VPM"
        base["leftBack"] = "45-091 ORBT"
        base["rightArm"] = "RF-024 TURNER"
        base["leftArm"] = "HI-32: BU-TT/A"
        s_100 = compute_ac_stats({**base, "generator": "VP-20C"})
        s_150 = compute_ac_stats({**base, "generator": "VE-20B"})
        self.assertEqual(s_100["dps"], s_150["dps"])

    def test_moonlight_and_tai_yang_shou_scaling(self) -> None:
        base = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightArm": "(NOTHING)",
            "rightBack": "(NOTHING)",
            "leftBack": "(NOTHING)",
            "arms": "AC-2000 TOOL ARM",
        }
        # MOONLIGHT benefits from both VE-20B EnergyFirearmSpec and BASHO MeleeSpecialization
        m_ling = compute_ac_stats({**base, "leftArm": "IA-C01W2: MOONLIGHT", "generator": "DF-GN-02 LING-TAI"})
        m_ve20b = compute_ac_stats({**base, "leftArm": "IA-C01W2: MOONLIGHT", "generator": "VE-20B"})
        m_basho = compute_ac_stats({**base, "leftArm": "IA-C01W2: MOONLIGHT", "arms": "AA-J-123 BASHO", "generator": "DF-GN-02 LING-TAI"})
        self.assertGreater(m_ve20b["dps"], m_ling["dps"])
        self.assertGreater(m_basho["dps"], m_ling["dps"])

        # TAI-YANG-SHOU ignores arm MeleeSpec and scales with Explosive OS tuning
        t_tool = compute_ac_stats({**base, "leftArm": "DF-ET-09 TAI-YANG-SHOU", "generator": "DF-GN-02 LING-TAI"})
        t_basho = compute_ac_stats({**base, "leftArm": "DF-ET-09 TAI-YANG-SHOU", "arms": "AA-J-123 BASHO", "generator": "DF-GN-02 LING-TAI"})
        t_os_exp = compute_ac_stats({**base, "leftArm": "DF-ET-09 TAI-YANG-SHOU", "generator": "DF-GN-02 LING-TAI"}, {"explosive": 5})
        self.assertEqual(t_tool["dps"], t_basho["dps"])
        self.assertGreater(t_os_exp["dps"], t_tool["dps"])

    def test_all_demo_equipped_builds_are_valid(self) -> None:
        for did, d in DEMO_PRESETS.items():
            st = compute_ac_stats(d["equipped"])
            self.assertTrue(st["valid"], f"Demo {did} equipped AC is invalid: {st}")

    def test_combat_range_and_homing_lock_cycle(self) -> None:
        # Close/mid weapons lacking IdealRange must not be misclassified as long-range sniper weapons
        kranich = CATALOG.get("Unit", "KRANICH/60Z")
        morley = CATALOG.get("Unit", "SB-033M MORLEY")
        earshot = CATALOG.get("Unit", "EARSHOT")
        kyoriku = CATALOG.get("Unit", "MA-T-223 KYORIKU")
        self.assertEqual(kranich["_range_band"], "close")
        self.assertLess(kranich["_range"], 140.0)
        self.assertEqual(morley["_range_band"], "close")
        self.assertEqual(earshot["_range_band"], "mid")
        self.assertEqual(kyoriku["_range_band"], "mid")

        # Genuine long-range sniper/rail weapons keep long band
        ve60sna = CATALOG.get("Unit", "VE-60SNA")
        self.assertEqual(ve60sna["_range_band"], "long")

        # Slow-locking Active Homing missile cycle includes HomingLockTime + PvE reliability factor
        act02 = CATALOG.get("Unit", "BML-G3/P05ACT-02")
        duo03 = CATALOG.get("Unit", "BML-G1/P32DUO-03")
        self.assertLess(act02["_dps"], 120.0)
        self.assertGreater(duo03["_dps"], act02["_dps"])


class TestSaveParser(unittest.TestCase):
    def test_invalid_file_raises(self) -> None:
        with self.assertRaises(ValueError):
            parse_save_bytes(b"NOT_A_SAVE_FILE")

    def test_truncated_bnd4_raises_value_error(self) -> None:
        bad = b"BND4" + b"\x00" * 8 + struct.pack("<i", 1) + b"\x00" * 48
        with self.assertRaises(ValueError):
            parse_save_bytes(bad)

    def test_synthetic_encrypted_sl2_parses_os_present(self) -> None:
        import hashlib
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from backend.save_parser import SL2_AES_KEY, CHECKSUM_TAIL

        def sec(name: str, payload: bytes) -> bytes:
            return name.encode("ascii").ljust(16, b"\x00") + struct.pack("<IIII", len(payload), 0, 0, 0) + payload

        eq = bytearray(0x2E0)
        struct.pack_into("<I", eq, 0xF0, 10010100)  # R-Arm: RF-024 TURNER
        struct.pack_into("<I", eq, 0xF8, 10010100)  # R-Back Weapon Bay: RF-024 TURNER
        struct.pack_into("<I", eq, 0x134, 50000000) # Head: HD-011 MELANDER
        struct.pack_into("<I", eq, 0x138, 51000000) # Core: BD-011 MELANDER
        struct.pack_into("<I", eq, 0x13C, 52000000) # Arms: AR-011 MELANDER
        struct.pack_into("<I", eq, 0x140, 53000000) # Legs: LG-011 MELANDER
        struct.pack_into("<I", eq, 0x148, 60070400) # Booster: BST-G1/P10
        struct.pack_into("<I", eq, 0x14C, 65000000) # Generator: AG-J-098 JOSO
        struct.pack_into("<I", eq, 0x150, 70000000) # FCS: FCS-G1/P01
        struct.pack_into("<IIII", eq, 0x290, 0x08000001, 10010100, 1, 1)
        struct.pack_into("<IIII", eq, 0x2A0, 0x18000002, 0x10000000 | 50000000, 1, 2)
        struct.pack_into("<IIII", eq, 0x2B0, 0x58000003, 0x50000000 | 65000000, 1, 3)
        struct.pack_into("<IIII", eq, 0x2C0, 0x68000004, 0x60000000 | 60070400, 1, 4)
        struct.pack_into("<IIII", eq, 0x2D0, 0x78000005, 0x70000000 | 70000000, 1, 5)

        gdm_payload = sec("EquipData", bytes(eq)) + sec("OsReinforce", b"\x01" + b"\x00" * 79)
        pt = bytearray(b"\x00\x00\x00\x00" + sec("GameDataMan", gdm_payload))
        pad = (-len(pt) - CHECKSUM_TAIL) % 16
        pt.extend(b"\x00" * pad)
        md5 = hashlib.md5(pt[4:]).digest()
        pt.extend(md5 + b"\x00" * 0x0C)
        iv = b"\x01" * 16
        enc = Cipher(algorithms.AES(SL2_AES_KEY), modes.CBC(iv)).encryptor()
        blob = iv + enc.update(bytes(pt)) + enc.finalize()
        hdr = bytearray(0x60)
        hdr[:4] = b"BND4"
        struct.pack_into("<i", hdr, 0x0C, 1)
        struct.pack_into("<qI", hdr, 0x48, len(blob), 0x60)
        parsed = parse_save_bytes(bytes(hdr) + blob, source_label="synth.sl2")
        self.assertTrue(parsed["md5_ok"])
        self.assertEqual(parsed["os_status"], "parsed")
        self.assertEqual(parsed["os_tuning"]["kinetic"], 1)
        self.assertEqual(parsed["os_tuning"]["weapon_bay"], False)
        self.assertEqual(parsed["os_tuning"]["expansions"], [])
        self.assertEqual(parsed["equipped"]["rightArm"], "RF-024 TURNER")
        self.assertEqual(parsed["equipped"]["rightBack"], "RF-024 TURNER")
        self.assertIn("HD-011 MELANDER", parsed["owned"]["head"])
        self.assertIn("AG-J-098 JOSO", parsed["owned"]["generator"])
        self.assertIn("BST-G1/P10", parsed["owned"]["booster"])
        self.assertIn("FCS-G1/P01", parsed["owned"]["fcs"])

    def test_parse_save_reads_equipped_expansion(self) -> None:
        import hashlib
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from backend.save_parser import CHECKSUM_TAIL, SL2_AES_KEY

        def sec(name: str, payload: bytes) -> bytes:
            return name.encode("ascii").ljust(16, b"\x00") + struct.pack("<IIII", len(payload), 0, 0, 0) + payload

        def build_with_exp(exp_id: int) -> dict[str, Any]:
            eq = bytearray(0x2E0)
            struct.pack_into("<I", eq, 0x118, exp_id)
            pt = bytearray(b"\x00\x00\x00\x00" + sec("GameDataMan", sec("EquipData", bytes(eq))))
            pt.extend(b"\x00" * ((-len(pt) - CHECKSUM_TAIL) % 16))
            pt.extend(hashlib.md5(pt[4:]).digest() + b"\x00" * 0x0C)
            iv = b"\x02" * 16
            enc = Cipher(algorithms.AES(SL2_AES_KEY), modes.CBC(iv)).encryptor()
            blob = iv + enc.update(bytes(pt)) + enc.finalize()
            hdr = bytearray(0x60)
            hdr[:4] = b"BND4"
            struct.pack_into("<i", hdr, 0x0C, 1)
            struct.pack_into("<qI", hdr, 0x48, len(blob), 0x60)
            return parse_save_bytes(bytes(hdr) + blob, source_label="exp.sl2")

        self.assertEqual(build_with_exp(75000000)["equipped"]["expansion"], "ASSAULT ARMOR")
        self.assertEqual(build_with_exp(75010000)["equipped"]["expansion"], "PULSE ARMOR")
        self.assertEqual(build_with_exp(75020000)["equipped"]["expansion"], "PULSE PROTECTION")
        self.assertEqual(build_with_exp(75030000)["equipped"]["expansion"], "TERMINAL ARMOR")
        self.assertIsNone(build_with_exp(0xFFFFFFFF)["equipped"]["expansion"])
        self.assertIsNone(build_with_exp(0)["equipped"]["expansion"])
        self.assertIsNone(build_with_exp(75999999)["equipped"]["expansion"])

    def test_os_reinforce_parsing_and_fallback(self) -> None:
        from backend.save_parser import parse_os_reinforce
        import struct

        self.assertEqual(parse_os_reinforce(None)[0], "missing")
        self.assertEqual(parse_os_reinforce(b"\x00" * 80)[0], "empty")
        self.assertEqual(parse_os_reinforce(b"\x01" * 40)[0], "present_manual")
        self.assertEqual(parse_os_reinforce(b"\x01" * 100)[0], "present_manual")

        # Out-of-range levels clamp cleanly to maxLv; [13]=PULSE ARMOR (max 2), [14]=PULSE PROTECTION (max 3)
        raw = [0] * 20
        raw[0] = 99  # kinetic max 5
        raw[3] = 99  # melee max 3
        raw[5] = 1   # mitigation
        raw[12] = 1  # ASSAULT ARMOR
        raw[13] = 2  # PULSE ARMOR (id=5020, 2/2)
        raw[14] = 1  # PULSE PROTECTION (id=5030, 0..3)
        raw[16] = 1  # Boost Kick
        raw[18] = 1  # Weapon Bay
        status, msg, os_t = parse_os_reinforce(struct.pack("<20I", *raw))
        self.assertEqual(status, "parsed")
        self.assertEqual(os_t["kinetic"], 5)
        self.assertEqual(os_t["melee"], 3)
        self.assertEqual(os_t["mitigation"], 1)
        self.assertTrue(os_t["weapon_bay"])
        self.assertTrue(os_t["boost_kick"])
        self.assertEqual(os_t["expansions"], ["ASSAULT ARMOR", "PULSE ARMOR", "PULSE PROTECTION"])
        self.assertIn("Weapon Bay", msg)

        # Real-save screenshot regression: [13]=2 alone maps to PULSE ARMOR, not PULSE PROTECTION
        raw_pa = [0] * 20
        raw_pa[13] = 2
        _, msg_pa, os_pa = parse_os_reinforce(struct.pack("<20I", *raw_pa))
        self.assertEqual(os_pa["expansions"], ["PULSE ARMOR"])
        self.assertIn("PULSE ARMOR", msg_pa)

    def test_real_save_if_present(self) -> None:
        saves = discover_save_files()
        if not saves:
            self.skipTest("No local AC60000.sl2 found")
        parsed = parse_save_file(saves[0]["path"])
        self.assertTrue(parsed["md5_ok"])
        self.assertGreater(parsed["unique_parts_count"], 10)
        st = compute_ac_stats(parsed["equipped"])
        if parsed["save_ap"]:
            self.assertEqual(st["ap"], parsed["save_ap"])
        # Ensure every equipped non-empty part is reported as owned (allowing Weapon Bay arm weapons on back slots)
        wb_on = bool((parsed.get("os_tuning") or {}).get("weapon_bay"))
        for slot, name in parsed["equipped"].items():
            if name and slot != "expansion":
                allowed = set(parsed["owned"][slot])
                if wb_on and slot == "rightBack":
                    allowed |= set(parsed["owned"]["rightArm"])
                elif wb_on and slot == "leftBack":
                    allowed |= set(parsed["owned"]["leftArm"])
                self.assertIn(name, allowed, f"{slot}={name} missing from owned")
        if parsed["os_status"] == "parsed":
            self.assertIsInstance(parsed["os_tuning"], dict)
            self.assertIn("weapon_bay", parsed["os_tuning"])
            self.assertIn("expansions", parsed["os_tuning"])


class TestOptimizer(unittest.TestCase):
    def test_all_presets_return_valid_sorted_diverse_builds(self) -> None:
        demo = DEMO_PRESETS["chapter1"]
        for preset in ("pve_auto", "pve_boss", "pve_mission", "pve_tank", "pve_shield"):
            res = optimize_builds(demo["owned"], preset_id=preset, current_build=demo["equipped"])
            self.assertIsNone(res["error"])
            self.assertGreaterEqual(len(res["builds"]), 3)
            self.assertIn("analysis", res["baseline"])
            self.assertTrue(res["baseline"]["analysis"]["archetype"])
            scores = [b["score"] for b in res["builds"]]
            self.assertEqual(scores, sorted(scores, reverse=True))
            sigs = [_build_signature(b["build"]) for b in res["builds"]]
            self.assertEqual(len(sigs), len(set(sigs)), f"Duplicate builds in {preset}")
            for b in res["builds"]:
                self.assertTrue(b["stats"]["valid"], f"Invalid build in {preset}")
                self.assertIn("analysis", b)

    def test_locks_excludes_and_leg_filter(self) -> None:
        res = optimize_builds(
            owned=None,
            preset_id="pve_boss",
            locked={"rightArm": "SG-027 ZIMMERMAN", "leftArm": "PB-033M ASHMEAD"},
            excluded=["LG-022T BORNEMISSZA", "VE-60SNA"],
            leg_types=["Bipedal"],
            os_tuning={"weapon_bay": True},
        )
        self.assertIsNone(res["error"])
        self.assertEqual(len(res["builds"]), 5)
        for b in res["builds"]:
            self.assertEqual(b["build"]["rightArm"], "SG-027 ZIMMERMAN")
            self.assertEqual(b["build"]["leftArm"], "PB-033M ASHMEAD")
            self.assertEqual(b["stats"]["legType"], "Bipedal")
            self.assertNotIn("VE-60SNA", b["build"].values())
            # Weapon Bay duplicate rule: arm weapon cannot also appear on paired back slot
            self.assertNotEqual(b["build"]["rightArm"], b["build"]["rightBack"])
            self.assertNotEqual(b["build"]["leftArm"], b["build"]["leftBack"])

    def test_upgrades_analysis(self) -> None:
        demo = DEMO_PRESETS["chapter1"]
        up = compute_shop_upgrades(demo["owned"], preset_id="pve_boss")
        self.assertIsNone(up["error"])
        self.assertGreater(len(up["single_upgrades"]), 0)
        self.assertIsNotNone(up["dream_build"])
        self.assertGreaterEqual(up["dream_build"]["score"], up["owned_best"]["score"])

    def test_pve_tank_and_shield_presets(self) -> None:
        tank = optimize_builds(owned=None, preset_id="pve_tank")["builds"][0]
        self.assertEqual(tank["stats"]["legType"], "Tank")
        shield = optimize_builds(owned=None, preset_id="pve_shield")["builds"][0]
        self.assertGreaterEqual(shield["stats"]["paWeaponCount"], 1)
        self.assertGreaterEqual(shield["stats"]["maxPAInterference"], 200)

    def test_invalid_locks_and_nothing_dedup(self) -> None:
        r_fake = optimize_builds(owned=None, locked={"head": "NO_SUCH_HEAD"})
        self.assertEqual(r_fake["builds"], [])
        self.assertIsNotNone(r_fake["error"])

        r_bst = optimize_builds(owned=None, locked={"booster": "(NOTHING)"}, leg_types=["Bipedal"])
        self.assertEqual(r_bst["builds"], [])
        self.assertIsNotNone(r_bst["error"])

        ll = _generate_weapon_loadouts(
            {s: ["(NOTHING)"] for s in ("rightArm", "leftArm", "rightBack", "leftBack")},
            {"ap": 50, "speed": 50, "stagger": 50, "damage": 50, "en": 50, "stability": 50},
        )
        self.assertEqual(len(ll), 1)

    def test_weapon_bay_off_blocks_arm_weapons_on_back(self) -> None:
        owned = dict(DEMO_PRESETS["midgame"]["owned"])
        owned["rightBack"] = ["BML-G1/P20MLT-04"]
        res = optimize_builds(owned=owned, os_tuning={"weapon_bay": False})
        self.assertIsNone(res["error"])
        for b in res["builds"]:
            self.assertIn(b["build"]["rightBack"], ("BML-G1/P20MLT-04", "(NOTHING)"))

    def test_weapon_bay_empty_back_and_duplicate_lock(self) -> None:
        owned = {
            "rightArm": ["SG-027 ZIMMERMAN"],
            "leftArm": ["HI-32: BU-TT/A"],
            "rightBack": [],
            "leftBack": ["BML-G1/P20MLT-04"],
            "head": ["HD-011 MELANDER"],
            "core": ["BD-011 MELANDER"],
            "arms": ["AR-011 MELANDER"],
            "legs": ["LG-011 MELANDER"],
            "booster": ["BST-G1/P10"],
            "fcs": ["FCS-G1/P01"],
            "generator": ["VP-20C"],
            "expansion": [],
        }
        res = optimize_builds(owned=owned, os_tuning={"weapon_bay": True})
        self.assertIsNone(res["error"])
        self.assertGreaterEqual(len(res["builds"]), 1)

        # Locking the only arm weapon onto the paired Weapon Bay back slot leaves the arm empty
        res_back = optimize_builds(
            owned=owned,
            locked={"rightBack": "SG-027 ZIMMERMAN"},
            os_tuning={"weapon_bay": True},
        )
        self.assertIsNone(res_back["error"])
        self.assertEqual(res_back["builds"][0]["build"]["rightArm"], "(NOTHING)")
        self.assertEqual(res_back["builds"][0]["build"]["rightBack"], "SG-027 ZIMMERMAN")

        dup = optimize_builds(
            owned=None,
            locked={"rightArm": "SG-027 ZIMMERMAN", "rightBack": "SG-027 ZIMMERMAN"},
            os_tuning={"weapon_bay": True},
        )
        self.assertEqual(dup["builds"], [])
        self.assertIn("Weapon Bay", dup["error"])

    def test_lightweight_leg_retries_light_generator(self) -> None:
        owned = {
            "rightArm": ["DF-GA-08 HU-BEN"],
            "leftArm": ["HI-32: BU-TT/A"],
            "rightBack": ["BML-G1/P20MLT-04"],
            "leftBack": ["BML-G1/P20MLT-04"],
            "head": ["HD-011 MELANDER"],
            "core": ["BD-011 MELANDER"],
            "arms": ["AR-011 MELANDER"],
            "legs": ["NACHTREIHER/42E"],
            "booster": ["BST-G1/P10"],
            "fcs": ["FCS-G1/P01"],
            "generator": ["AG-J-098 JOSO", "DF-GN-08 SAN-TAI"],
            "expansion": [],
        }
        res = optimize_builds(owned=owned, preset_id="pve_boss")
        self.assertIsNone(res["error"])
        self.assertEqual(res["builds"][0]["build"]["generator"], "AG-J-098 JOSO")

    def test_tank_upgrade_respects_excluded_and_missing_boosters(self) -> None:
        owned = {
            "rightArm": ["RF-024 TURNER"],
            "leftArm": ["HI-32: BU-TT/A"],
            "rightBack": ["BML-G1/P20MLT-04"],
            "leftBack": ["BML-G1/P20MLT-04"],
            "head": ["HD-011 MELANDER"],
            "core": ["BD-011 MELANDER"],
            "arms": ["AR-011 MELANDER"],
            "legs": ["LG-022T BORNEMISSZA"],
            "booster": ["BST-G1/P10"],
            "fcs": ["FCS-G1/P01"],
            "generator": ["VP-20C"],
            "expansion": [],
        }
        up = compute_shop_upgrades(
            owned=owned,
            custom_weights={"speed": 100, "ap": 0, "stagger": 0, "damage": 0, "en": 0, "stability": 0},
            excluded=["BST-G1/P10"],
        )
        self.assertFalse(any(u["slot"] == "legs" and CATALOG.get("Legs", u["part"])["LegType"] != "Tank" for u in up["single_upgrades"]))

    def test_nan_weight_ignored(self) -> None:
        from backend.optimizer import resolve_weights
        w = resolve_weights("pve_mission", {"ap": float("nan")})
        self.assertEqual(w["ap"], 75.0)

    def test_full_demo_back_slots_clean_and_booster_lock_rules(self) -> None:
        # Full Sandbox back slots should not contain arm-only weapons when weapon_bay=False
        self.assertNotIn("SG-027 ZIMMERMAN", DEMO_PRESETS["full"]["owned"]["rightBack"])
        # Locking a real booster must exclude Tank legs in both optimize and upgrades
        res = optimize_builds(owned=None, preset_id="pve_tank", locked={"booster": "ALULA/21E"})
        self.assertIsNone(res["error"])
        for b in res["builds"]:
            self.assertNotEqual(b["stats"]["legType"], "Tank")
            self.assertEqual(b["build"]["booster"], "ALULA/21E")
        up = compute_shop_upgrades(owned=DEMO_PRESETS["chapter1"]["owned"], preset_id="pve_tank", locked={"booster": "BST-G1/P10"})
        self.assertFalse(any(u["slot"] == "legs" and CATALOG.get("Legs", u["part"])["LegType"] == "Tank" for u in up["single_upgrades"]))
        # Locking booster="(NOTHING)" with Tank legs should succeed
        tank_res = optimize_builds(owned=None, preset_id="pve_tank", locked={"booster": "(NOTHING)"})
        self.assertIsNone(tank_res["error"])
        self.assertEqual(tank_res["builds"][0]["stats"]["legType"], "Tank")

    def test_tank_upgrade_booster_order_independent(self) -> None:
        base_owned = {
            "rightArm": ["RF-024 TURNER"], "leftArm": ["HI-32: BU-TT/A"],
            "rightBack": ["BML-G1/P20MLT-04"], "leftBack": ["BML-G1/P20MLT-04"],
            "head": ["HD-011 MELANDER"], "core": ["BD-011 MELANDER"],
            "arms": ["AR-011 MELANDER"], "legs": ["LG-022T BORNEMISSZA"],
            "fcs": ["FCS-G1/P01"], "generator": ["AG-J-098 JOSO"], "expansion": [],
        }
        w = {"speed": 100, "ap": 0, "stagger": 0, "damage": 0, "en": 0, "stability": 0}
        u1 = compute_shop_upgrades({**base_owned, "booster": ["ALULA/21E", "BST-G1/P10"]}, custom_weights=w)
        u2 = compute_shop_upgrades({**base_owned, "booster": ["BST-G1/P10", "ALULA/21E"]}, custom_weights=w)
        self.assertEqual(
            [(x["slot"], x["part"], x["score_delta"]) for x in u1["single_upgrades"]],
            [(x["slot"], x["part"], x["score_delta"]) for x in u2["single_upgrades"]],
        )

    def test_midweight_generator_seed_recovery(self) -> None:
        owned = {
            "rightArm": ["SG-027 ZIMMERMAN"], "leftArm": ["HI-32: BU-TT/A"],
            "rightBack": ["BML-G1/P20MLT-04"], "leftBack": ["BML-G1/P20MLT-04"],
            "head": ["HD-011 MELANDER"], "core": ["BD-011 MELANDER"],
            "arms": ["AR-011 MELANDER"], "legs": ["LAMMERGEIER/42F"],
            "booster": ["BST-G1/P10"], "fcs": ["FCS-G1/P01"],
            "generator": ["DF-GN-08 SAN-TAI", "AG-E-013 YABA", "DF-GN-02 LING-TAI"],
            "expansion": [],
        }
        res = optimize_builds(owned=owned, preset_id="pve_boss")
        self.assertIsNone(res["error"])
        self.assertEqual(res["builds"][0]["build"]["generator"], "AG-E-013 YABA")

    def test_pve_auto_archetype_diversity_and_synergy(self) -> None:
        res = optimize_builds(owned=None, preset_id="pve_auto", top_k=5)
        self.assertIsNone(res["error"])
        archs = {b["archetype"] for b in res["builds"]}
        self.assertGreaterEqual(len(archs), 2)
        self.assertTrue(res.get("analyzed_archetypes"))

        # Locking an Energy rifle triggers Energy Spec (VE-20B/C) + proper Firearm Spec arms
        lrb = optimize_builds(owned=None, preset_id="pve_auto", locked={"rightArm": "VE-66LRB"}, top_k=3)
        top_lrb = lrb["builds"][0]
        self.assertEqual(top_lrb["archetype"], "energy_spec")
        self.assertGreaterEqual(top_lrb["stats"]["enFirearmSpec"], 120)
        self.assertGreaterEqual(top_lrb["stats"]["armsFirearmSpec"], 85)

        up_auto = compute_shop_upgrades(DEMO_PRESETS["midgame"]["owned"], preset_id="pve_auto")
        self.assertIsNone(up_auto["error"])
        self.assertIsNotNone(up_auto["owned_best"])

        # Locking a signature weapon under pve_auto must still surface single-part upgrades
        up_locked = compute_shop_upgrades(DEMO_PRESETS["midgame"]["owned"], preset_id="pve_auto", locked={"rightArm": "VP-66LR"})
        self.assertIsNone(up_locked["error"])
        self.assertGreater(len(up_locked["single_upgrades"]), 0)

        # Locking and excluding the same part must reject cleanly; unknown preset falls back to pve_auto
        conflict = optimize_builds(owned=None, locked={"rightArm": "SG-027 ZIMMERMAN"}, excluded=["SG-027 ZIMMERMAN"])
        self.assertEqual(conflict["builds"], [])
        self.assertIsNotNone(conflict["error"])
        unknown_p = optimize_builds(owned=DEMO_PRESETS["chapter1"]["owned"], preset_id="no_such_preset")
        self.assertEqual(unknown_p["preset"], "pve_auto")

    def test_deadweight_and_stance_analysis(self) -> None:
        # Biped with 2 hard-stance cannons + BASHO arms + mid-range rifles should flag stance & arm firearm spec issues
        flawed = {
            "rightArm": "MA-J-200 RANSETSU-RF",
            "leftArm": "MA-J-200 RANSETSU-RF",
            "rightBack": "EARSHOT",
            "leftBack": "VE-60SNA",
            "head": "VE-44B",
            "core": "BD-012 MELANDER C3",
            "arms": "AA-J-123 BASHO",
            "legs": "VE-42A",
            "booster": "BST-G2/P06SPD",
            "fcs": "FC-008 TALBOT",
            "generator": "VP-20D",
            "expansion": "PULSE ARMOR",
        }
        st_biped = compute_ac_stats(flawed)
        self.assertGreaterEqual(st_biped["effectiveFiringStance"], 2)
        an_biped = analyze_build(flawed, st_biped)
        issue_texts = " ".join(i["text"] for i in an_biped["issues"])
        self.assertIn("Firearm Spec", issue_texts)
        self.assertIn("Firing Stance", issue_texts)

        # Swapping to Tetrapod legs clears effectiveFiringStance via hover
        tetra = dict(flawed, legs="LG-033M VERRILL")
        st_tetra = compute_ac_stats(tetra)
        self.assertEqual(st_tetra["effectiveFiringStance"], 0)
        self.assertIsNotNone(st_tetra["hoverSpeed"])

        # Tank with lunging melee must trigger a Tank+Melee warning
        tank_melee = {**flawed, "legs": "LG-022T BORNEMISSZA", "leftArm": "PB-033M ASHMEAD", "booster": None}
        an_tank = analyze_build(tank_melee, compute_ac_stats(tank_melee))
        self.assertIn("Tank", " ".join(i["text"] for i in an_tank["issues"]))

    def test_tight_en_recovery_uses_low_en_booster_and_fcs(self) -> None:
        tight_owned = {
            "rightArm": ["VE-66LRA"],
            "leftArm": ["VE-66LRA"],
            "rightBack": ["VP-60LCS"],
            "leftBack": ["VP-60LCS"],
            "head": ["AH-J-124 BASHO"],
            "core": ["BD-011 MELANDER"],
            "arms": ["AR-011 MELANDER"],
            "legs": ["LG-011 MELANDER"],
            "booster": ["IB-C03B: NGI 001", "BST-G1/P10"],
            "fcs": ["IB-C03F: WLT 001", "FCS-G1/P01"],
            "generator": ["VP-20C"],
            "expansion": [],
        }
        res = optimize_builds(tight_owned, preset_id="pve_auto")
        self.assertIsNone(res["error"])
        self.assertEqual(len(res["builds"]), 1)
        self.assertEqual(res["builds"][0]["build"]["booster"], "BST-G1/P10")
        self.assertEqual(res["builds"][0]["build"]["fcs"], "FCS-G1/P01")

    def test_pve_auto_baseline_and_upgrade_scores_consistent(self) -> None:
        opt = optimize_builds(owned=None, preset_id="pve_auto", locked={"rightArm": "VE-66LRB"}, top_k=1)
        b0 = opt["builds"][0]["build"]
        cmp_res = optimize_builds(
            owned=None,
            preset_id="pve_auto",
            locked={"rightArm": "VE-66LRB"},
            current_build=b0,
            top_k=1,
        )
        self.assertEqual(cmp_res["builds"][0]["score"], cmp_res["baseline"]["score"])

        up = compute_shop_upgrades(
            DEMO_PRESETS["midgame"]["owned"],
            preset_id="pve_auto",
            locked={"rightArm": "VP-66LR"},
        )
        self.assertGreater(len(up["single_upgrades"]), 0)
        for u in up["single_upgrades"]:
            self.assertAlmostEqual(
                u["new_score"],
                round(up["owned_best"]["score"] + u["score_delta"], 2),
                delta=0.02,
            )

    def test_full_catalog_upgrade_shortcut(self) -> None:
        up_full = compute_shop_upgrades(DEMO_PRESETS["full"]["owned"], preset_id="pve_auto")
        self.assertEqual(up_full["single_upgrades"], [])
        self.assertEqual(up_full["dream_build"]["missing_parts"], [])
        self.assertEqual(up_full["dream_build"]["score"], up_full["owned_best"]["score"])

        # Full non-expansion inventory with empty expansion (e.g. .sl2 save) still recommends an Expansion in Dream Build
        full_no_exp = {**DEMO_PRESETS["full"]["owned"], "expansion": []}
        up_no_exp = compute_shop_upgrades(full_no_exp, preset_id="pve_auto")
        self.assertEqual(up_no_exp["single_upgrades"], [])
        self.assertEqual(up_no_exp["dream_build"]["missing_parts"], [])
        self.assertNotEqual(up_no_exp["dream_build"]["build"]["expansion"], "(NOTHING)")

    def test_negative_score_diversity_floor(self) -> None:
        from backend.optimizer import _select_diverse
        base_b = dict(DEMO_PRESETS["chapter1"]["equipped"])
        b1 = {**base_b, "head": "HD-011 MELANDER"}
        b2 = {**base_b, "head": "HD-012 MELANDER C3", "core": "BD-011 MELANDER"}
        b3 = {**base_b, "head": "VP-44S", "core": "VP-40S"}
        st = compute_ac_stats(base_b)
        pool = [
            (-10.0, b1, st, "melee_rush"),
            (-11.0, b2, st, "mid_kinetic"),
            (-12.0, b3, st, "energy_spec"),
        ]
        picked = _select_diverse(pool, top_k=3, prefer_archetype_spread=True)
        self.assertEqual(len(picked), 3)

    def test_fcs_matching_and_archetype_identity(self) -> None:
        # Close-range melee_rush must not settle for weak starter FCS-G1/P01 or long-range VE-21A
        boss_res = optimize_builds(owned=None, preset_id="pve_boss", top_k=5)
        melee_builds = [b for b in boss_res["builds"] if b["archetype"] == "melee_rush"]
        self.assertTrue(melee_builds)
        self.assertNotIn(melee_builds[0]["build"]["fcs"], ("FCS-G1/P01", "VE-21A"))

        # Balteus mission top build must not pair close-range weapons with long-range VE-21A
        balt = optimize_builds(owned=None, mission_id="ch1_attack_the_watchpoint", top_k=3)
        self.assertNotEqual(balt["builds"][0]["build"]["fcs"], "VE-21A")

        # Full catalog preset identities: pve_tank leads with tank_juggernaut; pve_shield leads with pulse_breaker
        tank_top = optimize_builds(owned=None, preset_id="pve_tank", top_k=3)["builds"][0]
        self.assertEqual(tank_top["archetype"], "tank_juggernaut")
        shield_top = optimize_builds(owned=None, preset_id="pve_shield", top_k=3)["builds"][0]
        self.assertEqual(shield_top["archetype"], "pulse_breaker")

        # missile_kite must not equip hard-stance bazookas/cannons unless user-locked
        auto_res = optimize_builds(owned=None, preset_id="pve_auto", top_k=5)
        kite_builds = [b for b in auto_res["builds"] if b["archetype"] == "missile_kite"]
        for kb in kite_builds:
            self.assertEqual(kb["stats"]["hardStanceCount"], 0)

        # User locking a hard-stance weapon under tight leg/back constraints still yields valid builds
        locked_kite = optimize_builds(
            owned=None,
            preset_id="pve_auto",
            locked={"rightBack": "EARSHOT", "leftBack": "BML-G2/P03MLT-06", "legs": "KASUAR/42Z"},
            top_k=2,
        )
        self.assertIsNone(locked_kite["error"])
        self.assertGreaterEqual(len(locked_kite["builds"]), 1)

        # tetra_artillery must not pick short-range whip 44-143 HMMR
        tetra_builds = [b for b in auto_res["builds"] if b["archetype"] == "tetra_artillery"]
        for tb in tetra_builds:
            self.assertNotIn("44-143 HMMR", tb["build"].values())

    def test_capacity_budget_pruning_and_tight_lock_fallback(self) -> None:
        from backend.optimizer import _build_candidates, _estimate_capacity_budget

        # Tight lightweight legs inventory: heavy cannons exceed leg capacity and should be pruned when lighter weapons exist
        owned_light = {
            "rightArm": ["DF-GA-08 HU-BEN", "MA-E-210 ETSUJIN"],
            "leftArm": ["DF-GA-08 HU-BEN", "HI-32: BU-TT/A"],
            "rightBack": ["VE-60LCB", "BML-G1/P20MLT-04"],
            "leftBack": ["VE-60LCB", "BML-G1/P20MLT-04"],
            "head": ["HC-2000 FINDER EYE"],
            "core": ["CC-2000 ORBITER"],
            "arms": ["AC-2000 TOOL ARM"],
            "legs": ["NACHTREIHER/42E"],
            "booster": ["BST-G1/P10"],
            "fcs": ["FCS-G1/P01"],
            "generator": ["AG-J-098 JOSO"],
            "expansion": [],
        }
        cands = _build_candidates(owned_light, {}, set(), None, False)
        budget = _estimate_capacity_budget(cands, "mid_kinetic")
        self.assertGreater(budget["weapon_weight_cap"], 0.0)
        self.assertGreater(budget["weapon_en_cap"], 0.0)

        # Mixed Tank + Bipedal legs: must include Generator weight (>=3420), must NOT inflate by (max_leg.Weight - min_leg.Weight),
        # and must NOT charge Tank leg for Booster weight/EN.
        mixed_owned = {
            **owned_light,
            "legs": ["LG-022T BORNEMISSZA", "LG-011 MELANDER"],
        }
        mixed_cands = _build_candidates(mixed_owned, {}, set(), None, False)
        mixed_budget = _estimate_capacity_budget(mixed_cands, "energy_spec")
        tank_leg = CATALOG.get("Legs", "LG-022T BORNEMISSZA")
        biped_leg = CATALOG.get("Legs", "LG-011 MELANDER")
        common_w = (
            CATALOG.get("Head", "HC-2000 FINDER EYE")["Weight"]
            + CATALOG.get("Core", "CC-2000 ORBITER")["Weight"]
            + CATALOG.get("Arms", "AC-2000 TOOL ARM")["Weight"]
            + CATALOG.get("FCS", "FCS-G1/P01")["Weight"]
            + CATALOG.get("Generator", "AG-J-098 JOSO")["Weight"]
        )
        common_en = (
            CATALOG.get("Head", "HC-2000 FINDER EYE")["ENLoad"]
            + CATALOG.get("Core", "CC-2000 ORBITER")["ENLoad"]
            + CATALOG.get("Arms", "AC-2000 TOOL ARM")["ENLoad"]
            + CATALOG.get("FCS", "FCS-G1/P01")["ENLoad"]
        )
        bst = CATALOG.get("Booster", "BST-G1/P10")
        expected_w_cap = max(tank_leg["LoadLimit"], biped_leg["LoadLimit"] - bst["Weight"]) - common_w
        max_en_out = int(CATALOG.get("Generator", "AG-J-098 JOSO")["ENOutput"] * 0.01 * CATALOG.get("Core", "CC-2000 ORBITER")["GeneratorOutputAdj"])
        expected_en_cap = max_en_out - min(tank_leg["ENLoad"], biped_leg["ENLoad"] + bst["ENLoad"]) - common_en
        self.assertAlmostEqual(mixed_budget["weapon_weight_cap"], expected_w_cap, delta=1.0)
        self.assertAlmostEqual(mixed_budget["weapon_en_cap"], expected_en_cap, delta=1.0)

        res = optimize_builds(owned=owned_light, preset_id="pve_auto", top_k=3)
        self.assertIsNone(res["error"])
        self.assertGreaterEqual(len(res["builds"]), 1)
        self.assertTrue(all(b["stats"]["valid"] for b in res["builds"]))

        # Tight lock fallback must still not return empty from _generate_weapon_loadouts
        loadouts = _generate_weapon_loadouts(
            cands,
            {"ap": 50, "speed": 70, "stagger": 80, "damage": 90, "en": 60, "stability": 50},
            archetype_id="melee_rush",
            locked={"rightArm": "DF-GA-08 HU-BEN"},
        )
        self.assertGreaterEqual(len(loadouts), 1)

    def test_joint_core_gen_pair_and_full_catalog_latency(self) -> None:
        import time
        from backend.optimizer import _build_candidates, _optimize_frame_for_weapons

        # Genuine 2x2 diagonal jump where 1-slot coordinate ascent from (ORBITER, VP-20D/HOKUSHI/SAN-TAI)
        # cannot reach (VE-40A, VE-20B): VE-20B is outside cg_seeds (index 3, en_ratio < 0.35),
        # (ORBITER, VE-20B) fails EN shortfall, and (VE-40A, VP-20D/HOKUSHI/SAN-TAI) fail Overweight.
        owned_pair = {
            "rightArm": ["RF-025 SCUDDER"],
            "leftArm": ["MA-J-200 RANSETSU-RF"],
            "rightBack": ["VP-60LCS"],
            "leftBack": ["BML-G1/P20MLT-04"],
            "head": ["VE-44B"],
            "core": ["VE-40A", "CC-2000 ORBITER"],
            "arms": ["VP-46D"],
            "legs": ["LG-011 MELANDER"],
            "booster": ["IB-C03B: NGI 001"],
            "fcs": ["IB-C03F: WLT 001"],
            "generator": ["VP-20D", "DF-GN-08 SAN-TAI", "AG-T-005 HOKUSHI", "VE-20B"],
            "expansion": [],
        }
        cands_pair = _build_candidates(owned_pair, {}, set(), None, False)
        w_pair = {"ap": 100.0, "speed": 0.0, "stagger": 0.0, "damage": 80.0, "en": 5.0, "stability": 100.0}
        res_pair = _optimize_frame_for_weapons(
            ("RF-025 SCUDDER", "MA-J-200 RANSETSU-RF", "VP-60LCS", "BML-G1/P20MLT-04"),
            cands_pair,
            "(NOTHING)",
            w_pair,
            "pve_tank",
            {},
            archetype_id="pulse_breaker",
            max_results=1,
        )
        self.assertEqual(len(res_pair), 1)
        self.assertEqual(res_pair[0][1]["core"], "VE-40A")
        self.assertEqual(res_pair[0][1]["generator"], "VE-20B")

        # Tank legs must also work cleanly inside expanded legs[:5] + pair scan
        tank_res = optimize_builds(owned=None, preset_id="pve_tank", top_k=3)
        self.assertIsNone(tank_res["error"])
        self.assertEqual(tank_res["builds"][0]["build"]["booster"], "(NOTHING)")

        # Full 231-part catalog benchmark must remain fast (<= 1.5s CI margin; target <= 1.2s)
        t0 = time.perf_counter()
        full_res = optimize_builds(owned=None, preset_id="pve_auto", top_k=5)
        elapsed = time.perf_counter() - t0
        self.assertIsNone(full_res["error"])
        self.assertEqual(len(full_res["builds"]), 5)
        self.assertLessEqual(elapsed, 1.5, f"Full catalog optimize took {elapsed:.3f}s")

    def test_diverse_legs_within_top5_and_lightest_beam_fallback(self) -> None:
        from backend.optimizer import _build_candidates, _select_frame_inner_for_weapons, _weapon_profile, resolve_weights

        # 1. _select_frame_inner_for_weapons must retain highest-LoadLimit and lightest leg within [:5]
        # when top 5 by leg_key would otherwise crowd out the lightest leg.
        owned_6legs = {
            **DEMO_PRESETS["chapter1"]["owned"],
            "legs": [
                "VE-42A", "DF-LG-08 TIAN-QIANG", "2C-3000 WRECKER",
                "06-041 MIND ALPHA", "LG-011 MELANDER", "NACHTREIHER/42E",
            ],
        }
        cands_6 = _build_candidates(owned_6legs, {}, set(), None, False)
        wp = _weapon_profile(("RF-024 TURNER", "RF-024 TURNER", "BML-G1/P20MLT-04", "BML-G1/P20MLT-04"))
        sel = _select_frame_inner_for_weapons(cands_6, wp, "energy_spec", resolve_weights("pve_tank"))
        self.assertLessEqual(len(sel["legs"]), 5)
        self.assertIn("NACHTREIHER/42E", sel["legs"][:5])

        # 2. Empty-beam fallback in _generate_weapon_loadouts must consider lightest options and respect stance_cap
        # Right back has 3 heavy hard-stance cannons + 1 light non-stance missile; arms are heavy so budget forces fallback.
        tight_fb_owned = {
            "rightArm": ["DF-GA-08 HU-BEN"],
            "leftArm": ["DF-GA-08 HU-BEN"],
            "rightBack": ["VE-60LCB", "FASAN/60E", "SONGBIRDS", "BML-G1/P20MLT-04"],
            "leftBack": ["BML-G1/P20MLT-04"],
            "head": ["HC-2000 FINDER EYE"],
            "core": ["CC-2000 ORBITER"],
            "arms": ["AC-2000 TOOL ARM"],
            "legs": ["NACHTREIHER/42E"],
            "booster": ["BST-G1/P10"],
            "fcs": ["FCS-G1/P01"],
            "generator": ["AG-J-098 JOSO"],
            "expansion": [],
        }
        cands_fb = _build_candidates(tight_fb_owned, {"rightArm": "DF-GA-08 HU-BEN", "leftArm": "DF-GA-08 HU-BEN"}, set(), None, False)
        ll_fb = _generate_weapon_loadouts(
            cands_fb,
            {"ap": 50, "speed": 50, "stagger": 80, "damage": 90, "en": 50, "stability": 50},
            archetype_id="mid_kinetic",
            locked={"rightArm": "DF-GA-08 HU-BEN", "leftArm": "DF-GA-08 HU-BEN"},
        )
        self.assertTrue(any(w[2] == "BML-G1/P20MLT-04" for w in ll_fb), f"Expected lightest fallback BML-G1/P20MLT-04 in {ll_fb}")


class TestAPI(unittest.TestCase):
    def test_endpoints_direct(self) -> None:
        import asyncio
        import io
        from fastapi import HTTPException, UploadFile
        from backend.main import (
            OptimizeRequest,
            UpgradesRequest,
            api_check_save,
            api_get_demo,
            api_load_save,
            api_optimize,
            api_upgrades,
            api_upload_save,
            get_meta,
            serve_index,
        )

        meta = get_meta()
        self.assertEqual(len(meta["presets"]), 5)
        self.assertEqual(OptimizeRequest().preset, "pve_auto")
        demo = api_get_demo("chapter1")
        opt = api_optimize(OptimizeRequest(owned=demo["owned"], preset="pve_auto", current_build=demo["equipped"]))
        self.assertGreaterEqual(len(opt["builds"]), 3)
        self.assertIn("analysis", opt["baseline"])
        up = api_upgrades(UpgradesRequest(owned=demo["owned"], preset="pve_auto"))
        self.assertIn("single_upgrades", up)
        idx = serve_index()
        self.assertTrue(Path(idx.path).is_file())

        with self.assertRaises(HTTPException) as bad_up:
            asyncio.run(api_upload_save(UploadFile(filename="bad.sl2", file=io.BytesIO(b"INVALID"))))
        self.assertEqual(bad_up.exception.status_code, 400)

        class _OversizedUpload:
            filename = "huge.sl2"
            async def read(self, n: int) -> bytes:
                return b"\x00" * n

        with self.assertRaises(HTTPException) as big_up:
            asyncio.run(api_upload_save(_OversizedUpload()))  # type: ignore[arg-type]
        self.assertEqual(big_up.exception.status_code, 400)

        from unittest.mock import patch
        fake_save = [{"path": str(Path(__file__).resolve()), "steam_id": "0", "size": 1, "mtime": 1.0}]
        with patch("backend.main.discover_save_files", return_value=fake_save):
            with self.assertRaises(HTTPException) as ctx:
                api_check_save(r"C:\Windows\System32\drivers\etc\hosts")
            self.assertEqual(ctx.exception.status_code, 403)
            with self.assertRaises(HTTPException) as ctx2:
                api_load_save(r"C:\Windows\System32\drivers\etc\hosts")
            self.assertEqual(ctx2.exception.status_code, 403)

    def test_mission_api_endpoints(self) -> None:
        from backend.main import OptimizeRequest, UpgradesRequest, api_get_demo, api_optimize, api_upgrades, get_meta

        meta = get_meta()
        self.assertEqual(meta["chapters"], [1, 2, 3, 4, 5])
        self.assertGreaterEqual(len(meta["missions"]), 55)
        first_m = meta["missions"][0]
        for k in ("id", "chapter", "weights", "preset_base", "tactical_summary"):
            self.assertIn(k, first_m)

        demo_ch1 = api_get_demo("chapter1")
        self.assertEqual(demo_ch1["mission_progress"]["detection_mode"], "inventory_inferred")
        self.assertEqual(demo_ch1["mission_progress"]["inferred_chapter"], 1)

        demo_mid = api_get_demo("midgame")
        self.assertEqual(demo_mid["mission_progress"]["detection_mode"], "inventory_inferred")
        self.assertTrue(demo_mid["mission_progress"]["recommended_mission_id"])

        opt = api_optimize(
            OptimizeRequest(
                owned=demo_mid["owned"],
                preset="pve_tank",
                mission_id="ch1_attack_the_watchpoint",
                use_mission_preset=False,
            )
        )
        self.assertEqual(opt["mission"]["id"], "ch1_attack_the_watchpoint")
        self.assertGreaterEqual(len(opt["builds"]), 1)

        up = api_upgrades(
            UpgradesRequest(
                owned=demo_ch1["owned"],
                mission_id="ch3_destroy_the_ice_worm",
            )
        )
        self.assertEqual(up["mission"]["id"], "ch3_destroy_the_ice_worm")
        self.assertTrue(any("VE-60SNA" in w for w in up["mission_warnings"]))

    def test_arena_api_endpoints(self) -> None:
        from fastapi import HTTPException
        from backend.main import OptimizeRequest, UpgradesRequest, api_get_demo, api_optimize, api_upgrades, get_meta

        meta = get_meta()
        self.assertEqual(len(meta["arena"]), 41)

        demo_ch1 = api_get_demo("chapter1")
        self.assertEqual(demo_ch1["arena_progress"]["detection_mode"], "demo")
        self.assertEqual(demo_ch1["arena_progress"]["recommended_arena_id"], "arena_100")

        opt = api_optimize(
            OptimizeRequest(
                owned=demo_ch1["owned"],
                arena_id="arena_100",
            )
        )
        self.assertEqual(opt["arena"]["id"], "arena_100")
        self.assertIsNone(opt["mission"])
        self.assertGreaterEqual(len(opt["builds"]), 1)

        up = api_upgrades(
            UpgradesRequest(
                owned=demo_ch1["owned"],
                arena_id="arena_100",
            )
        )
        self.assertEqual(up["arena"]["id"], "arena_100")
        self.assertIsNone(up["mission"])

        with self.assertRaises(HTTPException) as ctx1:
            api_optimize(OptimizeRequest(owned=demo_ch1["owned"], mission_id="ch1_illegal_entry", arena_id="arena_100"))
        self.assertEqual(ctx1.exception.status_code, 400)

        with self.assertRaises(HTTPException) as ctx2:
            api_upgrades(UpgradesRequest(owned=demo_ch1["owned"], mission_id="ch1_illegal_entry", arena_id="arena_100"))
        self.assertEqual(ctx2.exception.status_code, 400)

        # Unknown arena_id warns honestly instead of silently falling back
        unk = api_optimize(OptimizeRequest(owned=demo_ch1["owned"], arena_id="arena_999"))
        self.assertIsNone(unk["arena"])
        self.assertTrue(any("arena_999" in w for w in unk["arena_warnings"]))


class TestMissionsCatalog(unittest.TestCase):
    def test_missions_catalog_schema_and_coverage(self) -> None:
        from backend.missions import (
            MISSION_CATALOG,
            MISSIONS_LIST,
            get_mission,
            summarize_mission,
            validate_missions_catalog,
        )
        from backend.optimizer import ARCHETYPES, PRESETS

        self.assertEqual(validate_missions_catalog(), [])
        self.assertGreaterEqual(len(MISSIONS_LIST), 55)
        self.assertEqual({m["chapter"] for m in MISSIONS_LIST}, {1, 2, 3, 4, 5})
        self.assertEqual({m["ng_cycle"] for m in MISSIONS_LIST}, {"NG", "NG+", "NG++"})
        self.assertTrue(any(m.get("branch_group") for m in MISSIONS_LIST))

        ids = [m["id"] for m in MISSIONS_LIST]
        orders = [m["order"] for m in MISSIONS_LIST]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(orders), len(set(orders)))

        for m in MISSIONS_LIST:
            self.assertIn(m["length"], {"short", "medium", "long"})
            self.assertIn(m["preset_base"], PRESETS)
            self.assertTrue(m["preferred_archetypes"])
            for aid in m["preferred_archetypes"]:
                self.assertIn(aid, ARCHETYPES)
            db = m["score_profile"]["defense_bias"]
            self.assertEqual(set(db.keys()), {"kinetic", "energy", "explosive"})
            self.assertGreaterEqual(sum(db.values()), 0.95)
            self.assertLessEqual(sum(db.values()), 1.05)
            if m["length"] == "long":
                self.assertEqual(m["score_profile"]["ammo_importance"], "high", f"{m['id']} long must have ammo_importance=high")

        ch1_ids = {mid for m in MISSIONS_LIST if m["chapter"] == 1 for mid in m.get("save_mission_ids", [])}
        self.assertTrue({2010, 7900, 7920, 7970, 7980}.issubset(ch1_ids))

        balteus = get_mission("ch1_attack_the_watchpoint")
        self.assertIsNotNone(balteus)
        self.assertGreater(balteus["score_profile"]["shield_break_bonus"], 0.0)

        ice_worm = get_mission("ch3_destroy_the_ice_worm")
        self.assertIsNotNone(ice_worm)
        self.assertIn("VE-60SNA", ice_worm["required_weapons"])

        self.assertIsNone(get_mission("unknown_mission"))
        summary = summarize_mission(MISSION_CATALOG["ch1_attack_the_watchpoint"])
        self.assertEqual(summary["id"], "ch1_attack_the_watchpoint")
        self.assertIn("tactical_summary", summary)


class TestMissionProgressParser(unittest.TestCase):
    @staticmethod
    def _build_synth_sl2(extra_pt_sections: bytes = b"") -> bytes:
        import hashlib
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from backend.save_parser import CHECKSUM_TAIL, SL2_AES_KEY

        def sec(name: str, payload: bytes) -> bytes:
            return name.encode("ascii").ljust(16, b"\x00") + struct.pack("<IIII", len(payload), 0, 0, 0) + payload

        eq = bytearray(0x2E0)
        struct.pack_into("<I", eq, 0xF0, 10010100)
        struct.pack_into("<I", eq, 0x134, 50000000)
        struct.pack_into("<I", eq, 0x138, 51000000)
        struct.pack_into("<I", eq, 0x13C, 52000000)
        struct.pack_into("<I", eq, 0x140, 53000000)
        struct.pack_into("<I", eq, 0x148, 60070400)
        struct.pack_into("<I", eq, 0x14C, 65000000)
        struct.pack_into("<I", eq, 0x150, 70000000)
        struct.pack_into("<IIII", eq, 0x290, 0x08000001, 10010100, 1, 1)
        struct.pack_into("<IIII", eq, 0x2A0, 0x18000002, 0x10000000 | 50000000, 1, 2)
        struct.pack_into("<IIII", eq, 0x2B0, 0x58000003, 0x50000000 | 65000000, 1, 3)
        struct.pack_into("<IIII", eq, 0x2C0, 0x68000004, 0x60000000 | 60070400, 1, 4)
        struct.pack_into("<IIII", eq, 0x2D0, 0x78000005, 0x70000000 | 70000000, 1, 5)

        gdm_payload = sec("EquipData", bytes(eq))
        pt = bytearray(b"\x00\x00\x00\x00" + sec("GameDataMan", gdm_payload) + extra_pt_sections)
        pad = (-len(pt) - CHECKSUM_TAIL) % 16
        pt.extend(b"\x00" * pad)
        md5 = hashlib.md5(pt[4:]).digest()
        pt.extend(md5 + b"\x00" * 0x0C)
        iv = b"\x02" * 16
        enc = Cipher(algorithms.AES(SL2_AES_KEY), modes.CBC(iv)).encryptor()
        blob = iv + enc.update(bytes(pt)) + enc.finalize()
        hdr = bytearray(0x60)
        hdr[:4] = b"BND4"
        struct.pack_into("<i", hdr, 0x0C, 1)
        struct.pack_into("<qI", hdr, 0x48, len(blob), 0x60)
        return bytes(hdr) + blob

    @staticmethod
    def _sec(name: str, payload: bytes) -> bytes:
        return name.encode("ascii").ljust(16, b"\x00") + struct.pack("<IIII", len(payload), 0, 0, 0) + payload

    def test_save_flags_tier1_cleared_and_open_candidate(self) -> None:
        mflag = struct.pack("<II", 256, 2) + b"".join([
            struct.pack("<II", 2010, 0x13),
            struct.pack("<II", 7900, 0x13),
            struct.pack("<II", 7920, 0x03),
            struct.pack("<II", 7970, 0x13),
            struct.pack("<II", 7980, 0x00),
            struct.pack("<II", 0, 0),
        ])
        mach = struct.pack("<I", 4) + b"".join([
            struct.pack("<IB", 2010, 0xFF),
            struct.pack("<IB", 7920, 0xFF),
            struct.pack("<IB", 7970, 0xFF),
            struct.pack("<IB", 7980, 0xFF),
        ])
        sl2 = self._build_synth_sl2(self._sec("MissionFlag", mflag) + self._sec("MissionAchieve", mach))
        parsed = parse_save_bytes(sl2, source_label="ch1_flags.sl2")
        mp = parsed["mission_progress"]
        self.assertEqual(mp["detection_mode"], "save_flags")
        self.assertEqual(mp["confidence"], "high")
        self.assertEqual(mp["recommended_mission_id"], "ch1_destroy_the_tester_ac")
        self.assertIn("ch1_destroy_the_tester_ac", mp["candidate_mission_ids"])
        self.assertIn("ch1_illegal_entry", mp["cleared_mission_ids"])
        self.assertIn("ch1_destroy_artillery_installations", mp["cleared_mission_ids"])

    def test_mission_achieve_rank_vs_0xff(self) -> None:
        from backend.save_parser import infer_mission_progress

        mp = infer_mission_progress({}, {2010: 0, 7980: 0xFF}, DEMO_PRESETS["chapter1"]["owned"])
        self.assertEqual(mp["detection_mode"], "save_flags")
        self.assertIn("ch1_illegal_entry", mp["cleared_mission_ids"])
        self.assertNotIn("ch1_attack_the_dam_complex", mp["cleared_mission_ids"])

        # Verified in-game mapping: 0=D, 1=C, 2=B, 3=A, 4=S, 0xFF=no rank
        mp_ranks = infer_mission_progress(
            {},
            {2120: 0, 2020: 1, 7980: 2, 2170: 3, 2050: 4, 2010: 0xFF},
            DEMO_PRESETS["chapter1"]["owned"],
        )
        self.assertEqual(mp_ranks["mission_ranks"], {
            "ch2_infiltrate_grid_086": "D",
            "ch1_attack_the_dam_complex": "C",
            "ch1_destroy_the_tester_ac": "B",
            "ch3_eliminate_vvii": "A",
            "ch1_attack_the_watchpoint": "S",
        })
        self.assertEqual(mp_ranks["s_ranked_mission_ids"], ["ch1_attack_the_watchpoint"])

    def test_unmapped_ids_fallback_to_inventory_inferred(self) -> None:
        mflag = struct.pack("<II", 256, 2) + struct.pack("<II", 999999, 0x13) + struct.pack("<II", 0, 0)
        sl2 = self._build_synth_sl2(self._sec("MissionFlag", mflag))
        parsed = parse_save_bytes(sl2, source_label="unmapped.sl2")
        mp = parsed["mission_progress"]
        self.assertEqual(mp["detection_mode"], "inventory_inferred")
        self.assertIn(mp["confidence"], {"medium", "low"})
        self.assertTrue(mp["recommended_mission_id"])
        self.assertGreaterEqual(len(mp["candidate_mission_ids"]), 1)

    def test_truncated_or_missing_mission_sections_safe(self) -> None:
        sl2_missing = self._build_synth_sl2(b"")
        mp_missing = parse_save_bytes(sl2_missing, source_label="missing.sl2")["mission_progress"]
        self.assertEqual(mp_missing["detection_mode"], "inventory_inferred")

        sl2_trunc = self._build_synth_sl2(
            self._sec("MissionFlag", b"\x00\x01\x00\x00\x02\x00")
            + self._sec("MissionAchieve", b"\x04\x00\x00\x00\xda\x07\x00")
        )
        mp_trunc = parse_save_bytes(sl2_trunc, source_label="trunc.sl2")["mission_progress"]
        self.assertEqual(mp_trunc["detection_mode"], "inventory_inferred")

    def test_local_save_if_present_parses_mission_progress(self) -> None:
        from backend.missions import MISSION_CATALOG

        saves = discover_save_files()
        if not saves:
            self.skipTest("No local AC60000.sl2 found")
        parsed = parse_save_file(saves[0]["path"])
        mp = parsed["mission_progress"]
        self.assertIn(mp["recommended_mission_id"], MISSION_CATALOG)
        self.assertGreaterEqual(len(mp["candidate_mission_ids"]), 1)

    def test_mission_achieve_with_zero_separator_reads_second_list(self) -> None:
        mach = (
            struct.pack("<I", 1)
            + struct.pack("<IB", 7980, 0xFF)
            + struct.pack("<I", 0)
            + struct.pack("<I", 1)
            + struct.pack("<IB", 2010, 0)
        )
        sl2 = self._build_synth_sl2(self._sec("MissionAchieve", mach))
        mp = parse_save_bytes(sl2, source_label="two_lists.sl2")["mission_progress"]
        self.assertIn("ch1_illegal_entry", mp["cleared_mission_ids"])

    def test_clue_parts_no_cross_chapter_false_escalation(self) -> None:
        from backend.save_parser import infer_mission_progress

        ch1_with_vp424 = {k: list(v) for k, v in DEMO_PRESETS["chapter1"]["owned"].items()}
        ch1_with_vp424["legs"].append("VP-424")
        self.assertLessEqual(infer_mission_progress({}, {}, ch1_with_vp424)["inferred_chapter"], 2)

        ch2_parts = {k: list(v) for k, v in DEMO_PRESETS["chapter1"]["owned"].items()}
        ch2_parts["rightArm"].append("SG-027 ZIMMERMAN")
        ch2_parts["rightBack"].append("SONGBIRDS")
        self.assertEqual(infer_mission_progress({}, {}, ch2_parts)["inferred_chapter"], 2)

        ch3_parts = {k: list(v) for k, v in ch2_parts.items()}
        ch3_parts["rightBack"].append("VE-60SNA")
        self.assertEqual(infer_mission_progress({}, {}, ch3_parts)["inferred_chapter"], 3)

    def test_save_flags_ch2_cleared_and_stale_open_flag_guarded(self) -> None:
        from backend.missions import MISSION_CATALOG
        from backend.save_parser import infer_mission_progress

        # 1. Stale Ch1 open flag (7980: 0) with full Ch5 inventory must NOT recommend Ch1 with high confidence
        mp_stale = infer_mission_progress({2010: 0x13, 7980: 0}, {}, DEMO_PRESETS["full"]["owned"])
        self.assertEqual(mp_stale["detection_mode"], "inventory_inferred")
        self.assertEqual(mp_stale["inferred_chapter"], 5)

        # 2. Ch2 save_mission_ids cleared without open_list must work without inferred_ch == 1 gate
        m_ch2 = MISSION_CATALOG["ch2_infiltrate_grid_086"]
        orig_ids = list(m_ch2["save_mission_ids"])
        try:
            m_ch2["save_mission_ids"] = [888001]
            ch2_owned = {k: list(v) for k, v in DEMO_PRESETS["chapter1"]["owned"].items()}
            ch2_owned["rightArm"].append("SG-027 ZIMMERMAN")
            mp_ch2 = infer_mission_progress({888001: 0x13}, {}, ch2_owned)
            self.assertEqual(mp_ch2["detection_mode"], "save_flags")
            self.assertEqual(mp_ch2["confidence"], "high")
        finally:
            m_ch2["save_mission_ids"] = orig_ids


class TestMissionOptimizer(unittest.TestCase):
    def test_balteus_mission_prioritizes_shield_break_and_explanations(self) -> None:
        res = optimize_builds(
            DEMO_PRESETS["midgame"]["owned"],
            mission_id="ch1_attack_the_watchpoint",
        )
        self.assertIsNone(res["error"])
        self.assertEqual(res["mission"]["id"], "ch1_attack_the_watchpoint")
        self.assertEqual(res["mission_warnings"], [])
        self.assertGreaterEqual(len(res["builds"]), 3)
        top = res["builds"][0]
        self.assertGreaterEqual(top["stats"]["maxPAInterference"], 140)
        joined_reasons = " ".join(top["reasons"]).lower()
        self.assertTrue(
            "balteus" in joined_reasons or "shield" in joined_reasons or "pulse" in joined_reasons,
            f"Expected shield/mission reason in {top['reasons']}",
        )

    def test_long_mission_penalizes_low_ammo(self) -> None:
        res = optimize_builds(
            DEMO_PRESETS["full"]["owned"],
            mission_id="ch4_intercept_the_redguns",
        )
        self.assertIsNone(res["error"])
        self.assertEqual(res["mission"]["id"], "ch4_intercept_the_redguns")
        self.assertLessEqual(res["builds"][0]["stats"]["lowAmmoCount"], 1)

    def test_ice_worm_requires_stun_needle_when_owned_and_warns_when_missing(self) -> None:
        res_full = optimize_builds(
            DEMO_PRESETS["full"]["owned"],
            mission_id="ch3_destroy_the_ice_worm",
        )
        self.assertIsNone(res_full["error"])
        self.assertEqual(res_full["mission_warnings"], [])
        self.assertTrue(
            any("VE-60SNA" in b["build"].values() for b in res_full["builds"][:2]),
            "Expected VE-60SNA in top Ice Worm builds when owned",
        )

        # Missing from inventory -> valid builds + warning
        res_ch1 = optimize_builds(
            DEMO_PRESETS["chapter1"]["owned"],
            mission_id="ch3_destroy_the_ice_worm",
        )
        self.assertIsNone(res_ch1["error"])
        self.assertGreaterEqual(len(res_ch1["builds"]), 1)
        self.assertTrue(any("VE-60SNA" in w for w in res_ch1["mission_warnings"]))

        # Excluded -> valid builds + warning
        res_exc = optimize_builds(
            DEMO_PRESETS["full"]["owned"],
            excluded=["VE-60SNA"],
            mission_id="ch3_destroy_the_ice_worm",
        )
        self.assertIsNone(res_exc["error"])
        self.assertTrue(any("VE-60SNA" in w for w in res_exc["mission_warnings"]))
        for b in res_exc["builds"]:
            self.assertNotIn("VE-60SNA", b["build"].values())

        # Blocked by locked shoulders -> valid builds + warning
        res_locked = optimize_builds(
            DEMO_PRESETS["full"]["owned"],
            locked={"rightBack": "SONGBIRDS", "leftBack": "EARSHOT"},
            mission_id="ch3_destroy_the_ice_worm",
        )
        self.assertIsNone(res_locked["error"])
        self.assertTrue(any("VE-60SNA" in w for w in res_locked["mission_warnings"]))

    def test_use_mission_preset_false_respects_user_preset_without_double_stacking(self) -> None:
        from backend.missions import get_mission
        from backend.optimizer import score_build

        res = optimize_builds(
            DEMO_PRESETS["full"]["owned"],
            preset_id="pve_tank",
            mission_id="ch1_attack_the_watchpoint",
            use_mission_preset=False,
        )
        self.assertIsNone(res["error"])
        self.assertEqual(res["mission"]["id"], "ch1_attack_the_watchpoint")
        self.assertEqual(res["builds"][0]["stats"]["legType"], "Tank")

        # Verify score_build replaces generic pve_shield +0.24 rather than double-stacking it
        m = get_mission("ch1_attack_the_watchpoint")
        st = res["builds"][0]["stats"]
        w = {"ap": 55, "speed": 75, "stagger": 85, "damage": 90, "en": 75, "stability": 55}
        sc_shield_preset = score_build(st, w, preset_id="pve_shield", mission=m)
        sc_auto_preset = score_build(st, w, preset_id="pve_auto", mission=m)
        self.assertAlmostEqual(sc_shield_preset, sc_auto_preset, delta=0.01)

    def test_unknown_mission_id_and_upgrades_with_mission(self) -> None:
        res_unk = optimize_builds(
            DEMO_PRESETS["chapter1"]["owned"],
            preset_id="pve_auto",
            mission_id="nonexistent_mission",
        )
        self.assertIsNone(res_unk["error"])
        self.assertIsNone(res_unk["mission"])
        self.assertGreaterEqual(len(res_unk["builds"]), 1)

        up = compute_shop_upgrades(
            DEMO_PRESETS["chapter1"]["owned"],
            mission_id="ch3_destroy_the_ice_worm",
        )
        self.assertIsNone(up["error"])
        self.assertEqual(up["mission"]["id"], "ch3_destroy_the_ice_worm")
        self.assertTrue(any("VE-60SNA" in w for w in up["mission_warnings"]))

    def test_ice_worm_infeasible_under_locks_warns_and_midgame_upgrades_surfaces_stun_needle(self) -> None:
        res_infeas = optimize_builds(
            DEMO_PRESETS["midgame"]["owned"],
            locked={"legs": "KASUAR/42Z", "rightArm": "DF-GA-08 HU-BEN", "leftArm": "PB-033M ASHMEAD"},
            mission_id="ch3_destroy_the_ice_worm",
        )
        self.assertIsNone(res_infeas["error"])
        if not any("VE-60SNA" in b["build"].values() for b in res_infeas["builds"]):
            self.assertTrue(any("VE-60SNA" in w for w in res_infeas["mission_warnings"]))

        mid_no_needle = {
            k: [p for p in v if p != "VE-60SNA"] for k, v in DEMO_PRESETS["midgame"]["owned"].items()
        }
        up_mid = compute_shop_upgrades(mid_no_needle, mission_id="ch3_destroy_the_ice_worm")
        self.assertIsNone(up_mid["error"])
        self.assertIn("VE-60SNA", [u["part"] for u in up_mid["single_upgrades"]])

    def test_empty_custom_weights_baseline_exclude_and_ice_worm_archetype_order(self) -> None:
        from backend.missions import get_mission

        balteus = get_mission("ch1_attack_the_watchpoint")
        res_empty_w = optimize_builds(
            DEMO_PRESETS["midgame"]["owned"],
            custom_weights={},
            mission_id="ch1_attack_the_watchpoint",
        )
        self.assertEqual(res_empty_w["weights"], {k: float(v) for k, v in balteus["weights"].items()})

        # Excluded required weapon must not inflate baseline score
        b_worm = dict(DEMO_PRESETS["full"]["equipped"])
        r_exc = optimize_builds(
            DEMO_PRESETS["full"]["owned"],
            excluded=["VE-60SNA"],
            current_build=b_worm,
            mission_id="ch3_destroy_the_ice_worm",
            top_k=1,
        )
        r_inc = optimize_builds(
            DEMO_PRESETS["full"]["owned"],
            excluded=[],
            current_build=b_worm,
            mission_id="ch3_destroy_the_ice_worm",
            top_k=1,
        )
        self.assertAlmostEqual(r_inc["baseline"]["score"] - r_exc["baseline"]["score"], 40.0, delta=0.1)

        # Ice Worm #1 build on midgame should be one of mission's preferred_archetypes
        worm = get_mission("ch3_destroy_the_ice_worm")
        r_worm = optimize_builds(DEMO_PRESETS["midgame"]["owned"], mission_id="ch3_destroy_the_ice_worm", top_k=3)
        self.assertIn(r_worm["builds"][0]["archetype"], worm["preferred_archetypes"])


class TestLogicAuditRegressions(unittest.TestCase):
    def test_stats_and_diagnostics_audit_fixes(self) -> None:
        from backend.stats import classify_archetype

        # A1-1 VP-60LT turret mag (3 turrets, not 3/10) with realistic PvE hit factor
        vp60lt = CATALOG.get("Unit", "VP-60LT")
        self.assertGreater(vp60lt["_dps"], 180.0)
        self.assertLess(vp60lt["_dps"], 320.0)

        # A1-2 Overheat Orbits without ATKHeatBuildup include cooldown downtime
        orbt = CATALOG.get("Unit", "45-091 ORBT")
        huxley = CATALOG.get("Unit", "BO-044 HUXLEY")
        self.assertLess(orbt["_dps"], orbt["_atk"] * orbt["RapidFire"])
        self.assertLess(huxley["_dps"], huxley["_atk"] * huxley["RapidFire"])

        # A1-4 HMMR is melee but not lunging melee
        hmmr = CATALOG.get("Unit", "44-143 HMMR")
        self.assertTrue(hmmr["_is_melee"])
        self.assertFalse(hmmr["_is_lunging_melee"])

        # A1-8 EARSHOT (16 total) flagged low ammo; VE-60LCB (32 uncharged) not falsely flagged
        self.assertTrue(CATALOG.get("Unit", "EARSHOT")["_is_low_ammo"])
        self.assertFalse(CATALOG.get("Unit", "VE-60LCB")["_is_low_ammo"])

        # A1-3 Hybrid missile lock check + long-range FCS warning
        b_hyb = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightArm": "RF-024 TURNER",
            "leftArm": "(NOTHING)",
            "rightBack": "BML-G1/P20MLT-04",
            "leftBack": "BML-G2/P03MLT-06",
            "fcs": "IA-C01F: OCELLUS",
        }
        an_hyb = analyze_build(b_hyb, compute_ac_stats(b_hyb))
        self.assertTrue(any("Missile Lock" in x["text"] for x in an_hyb["issues"]))

        b_lng = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightArm": "(NOTHING)",
            "leftArm": "(NOTHING)",
            "rightBack": "VE-60LCB",
            "leftBack": "VE-60SNA",
            "fcs": "IA-C01F: OCELLUS",
        }
        an_lng = analyze_build(b_lng, compute_ac_stats(b_lng))
        self.assertTrue(any("Long Assist" in x["text"] for x in an_lng["issues"]))

        # A1-6 Tank 75k-80k must not show Deadweight
        b_t76 = {
            **DEMO_PRESETS["full"]["equipped"],
            "legs": "EL-TL-11 FORTALEZA",
            "booster": "(NOTHING)",
            "rightArm": "DF-GA-08 HU-BEN",
            "leftArm": "DF-GA-08 HU-BEN",
            "rightBack": "BML-G1/P20MLT-04",
            "leftBack": "BML-G1/P20MLT-04",
            "head": "HD-011 MELANDER",
            "core": "BD-011 MELANDER",
            "arms": "AR-011 MELANDER",
            "generator": "VP-20C",
        }
        st_t76 = compute_ac_stats(b_t76)
        self.assertGreater(st_t76["totalWeight"], 75000)
        self.assertLess(st_t76["totalWeight"], 80000)
        self.assertNotEqual(st_t76["weightClass"], "Deadweight")
        self.assertFalse(st_t76["isDeadweight"])

        # A1-7 Empty weapon build warns; unknown unit name raises ValueError
        b_emp = {**DEMO_PRESETS["full"]["equipped"], "rightArm": "(NOTHING)", "leftArm": "(NOTHING)", "rightBack": "(NOTHING)", "leftBack": "(NOTHING)"}
        st_emp = compute_ac_stats(b_emp)
        self.assertEqual(classify_archetype(st_emp), "empty")
        self.assertTrue(analyze_build(b_emp, st_emp)["issues"])
        with self.assertRaises(ValueError):
            compute_ac_stats({**b_emp, "rightArm": "NO_SUCH_UNIT"})

    def test_search_and_constraint_audit_fixes(self) -> None:
        from backend.optimizer import _build_candidates, _select_active_archetypes

        # A2-1 Weapon Bay >= 2 arm weapons with empty back allows (NOTHING)
        owned_wb = {
            "rightArm": ["LR-037 HARRIS", "VE-66LRA"], "leftArm": ["HI-32: BU-TT/A"],
            "rightBack": [], "leftBack": ["BML-G1/P20MLT-04"],
            "head": ["HC-2000 FINDER EYE"], "core": ["CC-2000 ORBITER"],
            "arms": ["AC-2000 TOOL ARM"], "legs": ["NACHTREIHER/42E"],
            "booster": ["BST-G1/P10"], "fcs": ["FCS-G1/P01"],
            "generator": ["DF-GN-02 LING-TAI"], "expansion": [],
        }
        r_wb = optimize_builds(owned=owned_wb, os_tuning={"weapon_bay": True})
        self.assertIsNone(r_wb["error"])
        self.assertGreaterEqual(len(r_wb["builds"]), 1)

        # A2-2 ArmsLoadLimit budget respected
        r_arm = optimize_builds(owned=None, locked={"arms": "LAMMERGEIER/46F", "rightArm": "44-142 KRSV"}, preset_id="pve_tank")
        self.assertIsNone(r_arm["error"])
        self.assertGreaterEqual(len(r_arm["builds"]), 1)

        # A2-3 Downstream locked slot Weight/EN reserved
        owned_dl = {
            "rightArm": ["DF-GA-08 HU-BEN", "VE-66LRB", "LR-037 HARRIS", "HG-003 COQUILLETT"],
            "leftArm": ["DF-GA-08 HU-BEN", "VE-66LRB", "LR-037 HARRIS", "HG-003 COQUILLETT"],
            "rightBack": ["EARSHOT", "VE-60LCB", "BML-G1/P31DUO-02"], "leftBack": ["VE-60LCB"],
            "head": ["HC-2000 FINDER EYE"], "core": ["CC-2000 ORBITER"],
            "arms": ["AC-2000 TOOL ARM"], "legs": ["NACHTREIHER/42E"],
            "booster": ["BST-G1/P10"], "fcs": ["FCS-G1/P01"],
            "generator": ["AG-J-098 JOSO"], "expansion": [],
        }
        r_dl = optimize_builds(owned=owned_dl, locked={"leftBack": "VE-60LCB"}, preset_id="pve_boss")
        self.assertIsNone(r_dl["error"])
        self.assertGreaterEqual(len(r_dl["builds"]), 1)

        # A2-4 Lightweight generator VP-20S retained
        r_gen = optimize_builds(
            owned=None,
            locked={
                "legs": "NACHTREIHER/42E",
                "rightArm": "DF-GA-08 HU-BEN", "leftArm": "SG-027 ZIMMERMAN",
                "rightBack": "EARSHOT", "leftBack": "SONGBIRDS",
            },
            preset_id="pve_boss",
        )
        self.assertIsNone(r_gen["error"])
        self.assertEqual(r_gen["builds"][0]["build"]["generator"], "VP-20S")

        # A2-5 Low-EN head recovery
        owned_h = {
            "rightArm": ["SG-027 ZIMMERMAN"], "leftArm": ["HI-32: BU-TT/A"],
            "rightBack": ["SONGBIRDS"], "leftBack": ["SI-24: SU-Q5"],
            "head": ["HD-033M VERRILL", "LAMMERGEIER/44F", "DF-HD-08 TIAN-QIANG"],
            "core": ["CC-2000 ORBITER"], "arms": ["AC-2000 TOOL ARM"],
            "legs": ["NACHTREIHER/42E"], "booster": ["BST-G1/P10"],
            "fcs": ["FCS-G1/P01"], "generator": ["DF-GN-02 LING-TAI"], "expansion": [],
        }
        r_h = optimize_builds(owned=owned_h)
        self.assertIsNone(r_h["error"])
        self.assertEqual(r_h["builds"][0]["build"]["head"], "DF-HD-08 TIAN-QIANG")

        # A2-7 Dual-wield archetype activation
        owned_dw = dict(DEMO_PRESETS["midgame"]["owned"])
        owned_dw["rightArm"] = ["VP-66LR"]
        owned_dw["leftArm"] = ["VP-66LR"]
        owned_dw["rightBack"] = ["BML-G1/P20MLT-04"]
        owned_dw["leftBack"] = ["BML-G1/P20MLT-04"]
        owned_dw["generator"] = ["VE-20B", "VP-20C"]
        archs_dw = _select_active_archetypes(_build_candidates(owned_dw, {}, set(), None, False), "pve_auto", {})
        self.assertIn("energy_spec", archs_dw)
        self.assertIn("missile_kite", archs_dw)

        # A2-8 Locked legs respect allowed_leg_types
        r_leg_conflict = optimize_builds(owned=None, locked={"legs": "LG-022T BORNEMISSZA"}, leg_types=["Bipedal"])
        self.assertEqual(r_leg_conflict["builds"], [])
        self.assertIsNotNone(r_leg_conflict["error"])

    def test_scoring_mission_and_upgrade_audit_fixes(self) -> None:
        from backend.missions import get_mission
        from backend.optimizer import _pick_expansion, _resolve_mission_context, _unit_quick_score
        from backend.save_parser import infer_mission_progress

        # A2-6 dream_build >= single_upgrades[0] on shield missions
        for mid in ("ch1_attack_the_watchpoint", "ch5_shut_down_the_closure_satellite", "ch5_destroy_the_drive_block"):
            up = compute_shop_upgrades(DEMO_PRESETS["midgame"]["owned"], mission_id=mid)
            self.assertGreaterEqual(up["dream_build"]["score"], up["single_upgrades"][0]["new_score"] - 0.01)

        # A3-1 use_mission_preset=False respects pve_shield scoring
        rs = optimize_builds(None, preset_id="pve_shield", mission_id="ch1_destroy_the_tester_ac", use_mission_preset=False, top_k=3)
        self.assertGreaterEqual(rs["builds"][0]["stats"]["maxPAInterference"], 450)
        self.assertEqual(rs["builds"][0]["archetype"], "pulse_breaker")

        # A3-2 Ch2 inventory with Ch1 flags does not misclassify as Ch1 high confidence
        ch2_owned = {k: list(v) for k, v in DEMO_PRESETS["chapter1"]["owned"].items()}
        ch2_owned["rightArm"].append("SG-027 ZIMMERMAN")
        ch2_owned["rightBack"].append("SONGBIRDS")
        mp2 = infer_mission_progress({2010: 0x13, 7900: 0x13, 7920: 0x03, 7970: 0x13, 7980: 0x13}, {}, ch2_owned)
        self.assertEqual(mp2["detection_mode"], "inventory_inferred")
        self.assertEqual(mp2["inferred_chapter"], 2)

        # A3-3 Exact score equality when re-evaluating returned builds as baseline
        for kw in ({"preset_id": "pve_auto"}, {"mission_id": "ch1_attack_the_watchpoint"}):
            res = optimize_builds(None, top_k=5, **kw)
            for b in res["builds"]:
                cmp_res = optimize_builds(None, current_build=b["build"], top_k=1, **kw)
                self.assertEqual(b["score"], cmp_res["baseline"]["score"])

        # A3-6 aoe_bonus applies on medium mission during quick scoring
        m_esc = get_mission("ch1_escort_the_weaponized_mining_ship")
        w_esc = {k: float(v) for k, v in m_esc["weights"].items()}
        m_noaoe = {**m_esc, "score_profile": {**m_esc["score_profile"], "aoe_bonus": 0.0}}
        self.assertGreater(
            _unit_quick_score("Vvc-760PR", w_esc, m_esc["preset_base"], "mid_kinetic", mission=m_esc),
            _unit_quick_score("Vvc-760PR", w_esc, m_esc["preset_base"], "mid_kinetic", mission=m_noaoe),
        )

        # A3-7 Partial custom_weights preserves unspecified mission weights
        _, w_part, _ = _resolve_mission_context("pve_auto", {"ap": 100}, "ch1_attack_the_watchpoint", True)
        balteus = get_mission("ch1_attack_the_watchpoint")
        self.assertEqual(w_part["ap"], 100.0)
        self.assertEqual(w_part["stagger"], float(balteus["weights"]["stagger"]))
        self.assertEqual(w_part["speed"], float(balteus["weights"]["speed"]))

        # A3-8 _pick_expansion keeps TERMINAL ARMOR for tank_juggernaut under pve_boss
        self.assertEqual(
            _pick_expansion(["ASSAULT ARMOR", "PULSE ARMOR", "TERMINAL ARMOR"], "pve_boss", None, archetype_id="tank_juggernaut"),
            "TERMINAL ARMOR",
        )

    def test_weapon_bay_autoswap_and_honest_brute_dream_dominance(self) -> None:
        from backend.optimizer import _canonicalize_bay_arms

        # Heavier arm weapon auto-swaps to back slot when unlocked under Weapon Bay
        w_in = ("DF-GA-08 HU-BEN", "HI-32: BU-TT/A", "HG-003 COQUILLETT", "BML-G1/P20MLT-04")
        self.assertEqual(_canonicalize_bay_arms(w_in, {}, False), w_in)
        self.assertEqual(
            _canonicalize_bay_arms(w_in, {}, True),
            ("HG-003 COQUILLETT", "HI-32: BU-TT/A", "DF-GA-08 HU-BEN", "BML-G1/P20MLT-04"),
        )
        self.assertEqual(_canonicalize_bay_arms(w_in, {"rightArm": "DF-GA-08 HU-BEN"}, True), w_in)
        w_empty_back = ("SG-027 ZIMMERMAN", "HI-32: BU-TT/A", "(NOTHING)", "BML-G1/P20MLT-04")
        self.assertEqual(_canonicalize_bay_arms(w_empty_back, {}, True), w_empty_back)

        # Low-utility back launchers must not block dual Weapon Bay arm guns on shoulders
        owned_util_back = {
            "rightArm": ["RF-024 TURNER", "SG-027 ZIMMERMAN", "HG-003 COQUILLETT"],
            "leftArm": ["RF-024 TURNER", "SG-027 ZIMMERMAN", "HG-003 COQUILLETT"],
            "rightBack": [],
            "leftBack": ["MA-T-223 KYORIKU", "MA-T-222 KYORAI"],
            "head": ["HD-011 MELANDER"], "core": ["BD-011 MELANDER"],
            "arms": ["AR-011 MELANDER"], "legs": ["LG-011 MELANDER"],
            "booster": ["BST-G1/P10"], "fcs": ["FCS-G1/P01"], "generator": ["VP-20C"], "expansion": [],
        }
        r_util = optimize_builds(owned=owned_util_back, os_tuning={"weapon_bay": True}, preset_id="pve_boss")
        self.assertIsNone(r_util["error"])
        self.assertNotIn(r_util["builds"][0]["build"]["leftBack"], ("MA-T-223 KYORIKU", "MA-T-222 KYORAI"))

        # ch3_eliminate_honest_brute: dream_build must beat single HMMR upgrade on midgame
        up_hb = compute_shop_upgrades(DEMO_PRESETS["midgame"]["owned"], mission_id="ch3_eliminate_honest_brute")
        self.assertGreaterEqual(up_hb["dream_build"]["score"], up_hb["single_upgrades"][0]["new_score"] - 0.01)

    def test_cqc_fcs_weighting_no_contradiction_and_deadweight_strength(self) -> None:
        from backend.optimizer import _explain_build

        base_cqc = {
            "rightArm": "HG-003 COQUILLETT",
            "leftArm": "HI-32: BU-TT/A",
            "rightBack": "BML-G1/P31DUO-02",
            "leftBack": "BML-G1/P31DUO-02",
            "head": "HD-011 MELANDER",
            "core": "VP-40S",
            "arms": "VP-46S",
            "legs": "NACHTREIHER/42E",
            "booster": "BST-G2/P04",
            "generator": "AG-J-098 JOSO",
            "expansion": "ASSAULT ARMOR",
        }
        st_slt = compute_ac_stats({**base_cqc, "fcs": "FCS-G2/P10SLT"})
        st_abbot = compute_ac_stats({**base_cqc, "fcs": "FC-006 ABBOT"})
        st_talbot = compute_ac_stats({**base_cqc, "fcs": "FC-008 TALBOT"})
        self.assertGreater(st_abbot["rangeSynergy"], st_slt["rangeSynergy"])
        self.assertGreater(st_talbot["rangeSynergy"], st_slt["rangeSynergy"])
        self.assertTrue(st_slt["fcsRangeWarning"])
        reasons_slt = _explain_build({**base_cqc, "fcs": "FCS-G2/P10SLT"}, st_slt, "pve_boss", "melee_rush")
        self.assertFalse(any("matches weapon range band" in r for r in reasons_slt))

        # Healthy non-Tank build outside 75k-80k must not brag about avoiding deadweight
        an_ok = analyze_build({**base_cqc, "fcs": "FC-006 ABBOT"}, st_abbot)
        self.assertFalse(any("deadweight" in s.lower() for s in an_ok["strengths"]))

    def test_akimbo_range_mismatch_and_enemy_en_resist(self) -> None:
        from backend.missions import get_mission, validate_missions_catalog
        from backend.optimizer import score_build, _explain_build

        self.assertEqual(validate_missions_catalog(), [])

        base = {
            "rightBack": "BML-G1/P20MLT-04",
            "leftBack": "BML-G1/P20MLT-04",
            "head": "HD-011 MELANDER",
            "core": "VP-40S",
            "arms": "VP-46S",
            "legs": "NACHTREIHER/42E",
            "booster": "BST-G2/P04",
            "fcs": "FC-008 TALBOT",
            "generator": "VE-20C",
            "expansion": "ASSAULT ARMOR",
        }
        # Akimbo pistols (including Burst Handgun SAMPU) flagged properly and rewarded in score_build
        st_akimbo = compute_ac_stats({**base, "rightArm": "HG-003 COQUILLETT", "leftArm": "MA-E-211 SAMPU"})
        self.assertTrue(st_akimbo["akimboPistol"])
        self.assertTrue(st_akimbo["akimboPair"])
        self.assertFalse(st_akimbo["armRangeMismatch"])

        # Mismatched direct-fire primary arm pair flagged; close gun + back hard-stance cannon is NOT flagged
        st_mis = compute_ac_stats({**base, "rightArm": "WR-0777 SWEET SIXTEEN", "leftArm": "VE-66LRA"})
        self.assertTrue(st_mis["armRangeMismatch"])
        an_mis = analyze_build({**base, "rightArm": "WR-0777 SWEET SIXTEEN", "leftArm": "VE-66LRA"}, st_mis)
        self.assertTrue(any("mismatched engagement ranges" in i["text"] for i in an_mis["issues"]))

        st_punish = compute_ac_stats({**base, "rightArm": "SG-027 ZIMMERMAN", "leftArm": "HI-32: BU-TT/A", "rightBack": "VE-60SNA"})
        self.assertFalse(st_punish["armRangeMismatch"])

        # enemy_en_resist adjusts score for EN-heavy loadouts against CEL 240 vs Smart Cleaner
        en_build = {**base, "legs": "VP-422", "core": "VP-40S", "rightArm": "VP-66LR", "leftArm": "VP-66LR"}
        st_en = compute_ac_stats(en_build)
        self.assertTrue(st_en["valid"], f"Expected valid EN build, got: {st_en}")
        w = {"ap": 50, "speed": 65, "stagger": 80, "damage": 90, "en": 70, "stability": 55}
        ibis = get_mission("ch4_reach_the_coral_convergence")
        cleaner = get_mission("ch2_infiltrate_grid_086")
        ibis_neutral = {**ibis, "score_profile": {**ibis["score_profile"], "enemy_en_resist": 0.0}}
        clean_neutral = {**cleaner, "score_profile": {**cleaner["score_profile"], "enemy_en_resist": 0.0}}
        sc_ibis = score_build(st_en, w, "pve_boss", "energy_spec", mission=ibis, use_mission_preset=True)
        sc_ibis_0 = score_build(st_en, w, "pve_boss", "energy_spec", mission=ibis_neutral, use_mission_preset=True)
        sc_clean = score_build(st_en, w, "pve_mission", "energy_spec", mission=cleaner, use_mission_preset=True)
        sc_clean_0 = score_build(st_en, w, "pve_mission", "energy_spec", mission=clean_neutral, use_mission_preset=True)
        self.assertLess(sc_ibis, sc_ibis_0)
        self.assertGreater(sc_clean, sc_clean_0)
        self.assertTrue(any("EN resistance" in r for r in _explain_build(en_build, st_en, "pve_boss", "energy_spec", mission=ibis)))
        self.assertTrue(any("low EN defense" in r for r in _explain_build(en_build, st_en, "pve_mission", "energy_spec", mission=cleaner)))

    def test_backlog_batch1_and_quick_wins(self) -> None:
        import hashlib
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from backend.missions import get_mission, summarize_mission
        from backend.optimizer import _select_diverse
        from backend.save_parser import CHECKSUM_TAIL, EQ_INVENTORY_MAX_SLOTS, EQ_INVENTORY_OFFSET, SL2_AES_KEY
        from backend.stats import _fcs_range_warning

        # B-01: _fcs_range_warning uses DPS+AccImpact-weighted average range (130m close cutoff)
        fcs_bad_close = {"Name": "FCS-G2/P10SLT", "CloseRangeAssist": 20, "MediumRangeAssist": 80, "LongRangeAssist": 80}
        heavy_cqc = {"_is_homing": False, "_is_melee": False, "_range": 90.0, "_dps": 900.0, "_acc_ips": 600.0}
        light_long = {"_is_homing": False, "_is_melee": False, "_range": 350.0, "_dps": 150.0, "_acc_ips": 100.0}
        w_rng = _fcs_range_warning(fcs_bad_close, [heavy_cqc, light_long])
        self.assertIsNotNone(w_rng)
        self.assertIn("Close-range", w_rng)

        # B-04: owned_fcs annotates unowned recommendations and lists owned FCS
        w_own = _fcs_range_warning(fcs_bad_close, [heavy_cqc], owned_fcs={"FCS-G1/P01", "FCS-G2/P10SLT"})
        self.assertIsNotNone(w_own)
        self.assertIn("not owned yet", w_own)
        self.assertIn("FCS-G1/P01", w_own)

        # B-02: _select_diverse prefers distinct weapon sets before repeating same 4 weapons
        base_b = dict(DEMO_PRESETS["chapter1"]["equipped"])
        st = compute_ac_stats(base_b)
        same_w_diff_frame = {**base_b, "head": "HD-011 MELANDER", "core": "BD-011 MELANDER"}
        diff_w = {**base_b, "rightArm": "HG-003 COQUILLETT", "head": "VP-44S", "core": "VP-40S"}
        picked = _select_diverse(
            [
                (100.0, base_b, st, "mid_kinetic"),
                (99.0, same_w_diff_frame, st, "mid_kinetic"),
                (95.0, diff_w, st, "mid_kinetic"),
            ],
            top_k=2,
            prefer_archetype_spread=False,
        )
        self.assertEqual(len(picked), 2)
        self.assertEqual(picked[1][1]["rightArm"], "HG-003 COQUILLETT")

        # B-06: warn when inventory hits EQ_INVENTORY_MAX_SLOTS occupied entries
        def sec(name: str, payload: bytes) -> bytes:
            return name.encode("ascii").ljust(16, b"\x00") + struct.pack("<IIII", len(payload), 0, 0, 0) + payload

        eq = bytearray(EQ_INVENTORY_OFFSET + EQ_INVENTORY_MAX_SLOTS * 16)
        for i in range(EQ_INVENTORY_MAX_SLOTS):
            struct.pack_into("<IIII", eq, EQ_INVENTORY_OFFSET + i * 16, 0x08000001, 10010100, 1, i + 1)
        gdm_payload = sec("EquipData", bytes(eq))
        pt = bytearray(b"\x00\x00\x00\x00" + sec("GameDataMan", gdm_payload))
        pt.extend(b"\x00" * ((-len(pt) - CHECKSUM_TAIL) % 16))
        pt.extend(hashlib.md5(pt[4:]).digest() + b"\x00" * 0x0C)
        iv = b"\x02" * 16
        enc = Cipher(algorithms.AES(SL2_AES_KEY), modes.CBC(iv)).encryptor()
        blob = iv + enc.update(bytes(pt)) + enc.finalize()
        hdr = bytearray(0x60)
        hdr[:4] = b"BND4"
        struct.pack_into("<i", hdr, 0x0C, 1)
        struct.pack_into("<qI", hdr, 0x48, len(blob), 0x60)
        parsed = parse_save_bytes(bytes(hdr) + blob, source_label="full_slots.sl2")
        self.assertTrue(any("1024-slot" in w for w in parsed["warnings"]))

        # B-08: summarize_mission exposes enemy_en_resist
        ibis_sum = summarize_mission(get_mission("ch4_reach_the_coral_convergence"))
        self.assertIn("enemy_en_resist", ibis_sum)
        self.assertIsNotNone(ibis_sum["enemy_en_resist"])

        # F-04: get_meta exposes archetypes & optimize_builds/API filter by archetype
        from backend.main import OptimizeRequest, UpgradesRequest, api_optimize, api_upgrades, get_meta

        meta = get_meta()
        arch_ids = {a["id"] for a in meta["archetypes"]}
        self.assertIn("tetra_artillery", arch_ids)

        bad_arch = optimize_builds(owned=None, archetype="not_a_real_archetype")
        self.assertTrue(bad_arch["error"])

        tdata = api_optimize(OptimizeRequest(
            owned=None,
            preset="pve_auto",
            archetype="tetra_artillery",
            top_k=3,
        ))
        self.assertIsNone(tdata["error"])
        self.assertEqual(tdata["archetype"], "tetra_artillery")
        self.assertTrue(tdata["builds"])
        self.assertTrue(all(b["stats"]["legType"] == "Tetrapod" for b in tdata["builds"]))

        udata = api_upgrades(UpgradesRequest(
            owned=DEMO_PRESETS["midgame"]["owned"],
            preset="pve_auto",
            archetype="tetra_artillery",
        ))
        self.assertIsNone(udata["error"])
        self.assertEqual(udata["owned_best"]["stats"]["legType"], "Tetrapod")

    def test_charge_dps_pairing_tags_and_combo_upgrades(self) -> None:
        from backend.upgrades import compute_shop_upgrades

        # B-05: Charge-mode derived stats & goodChargeCount flagged on strong charge weapons
        harris = CATALOG.get("Unit", "LR-037 HARRIS")
        self.assertGreater(harris["_chg_dps"], 0.0)
        self.assertIn("_has_good_charge", harris)
        self.assertTrue(CATALOG.get("Unit", "PB-033M ASHMEAD")["_has_good_charge"])

        # F-06: Behavior-based pairing tags derived from stats
        zim = CATALOG.get("Unit", "SG-027 ZIMMERMAN")
        self.assertIn("akimbo_preferred", zim["_pairing_tags"])
        self.assertIn("solo_reliable", CATALOG.get("Unit", "RF-024 TURNER")["_pairing_tags"])
        self.assertIn("burst_punish", CATALOG.get("Unit", "PB-033M ASHMEAD")["_pairing_tags"])

        base_b = {
            **DEMO_PRESETS["chapter1"]["equipped"],
            "rightArm": "LR-037 HARRIS",
            "leftArm": "PB-033M ASHMEAD",
        }
        st = compute_ac_stats(base_b)
        self.assertGreaterEqual(st["goodChargeCount"], 1)
        self.assertIn("hasStaggerPunishCombo", st)
        an = analyze_build(base_b, st)
        self.assertTrue(any("charge-mode" in s for s in an["strengths"]))

        # F-07: compute_shop_upgrades returns combo_upgrades list without error
        up = compute_shop_upgrades(owned=DEMO_PRESETS["chapter1"]["owned"], preset_id="pve_boss")
        self.assertIsNone(up["error"])
        self.assertIsInstance(up["combo_upgrades"], list)
        for c in up["combo_upgrades"]:
            self.assertEqual(len(c["parts"]), 2)
            self.assertGreater(c["score_delta"], 1.0)

        # D-03: short-range shotgun/handgun tip on mid-range mission without close_range trait
        from backend.missions import get_mission
        mid_mission = {"recommended_traits": ["mid_range"]}
        sg_build = {**base_b, "rightArm": "SG-027 ZIMMERMAN"}
        an_sg = analyze_build(sg_build, compute_ac_stats(sg_build), mission=mid_mission)
        self.assertTrue(any("ricochet" in i["text"].lower() for i in an_sg["issues"]))

        # F-05: verified Fextralife percentage enemy_en_resist entries present
        self.assertEqual(get_mission("ch3_destroy_the_ice_worm")["score_profile"]["enemy_en_resist"], -0.07)
        self.assertEqual(get_mission("ch5_destroy_the_drive_block")["score_profile"]["enemy_en_resist"], 0.28)
        self.assertEqual(get_mission("ch5_shut_down_the_closure_satellite")["score_profile"]["enemy_en_resist"], 0.0)
        self.assertEqual(get_mission("ch5_coral_release")["score_profile"]["enemy_en_resist"], 0.07)
        # F-05 from NpcParam.param (0x1B4 EN multiplier -> resist = round(1 - mult, 2))
        self.assertEqual(get_mission("ch1_illegal_entry")["score_profile"]["enemy_en_resist"], -0.14)
        self.assertEqual(get_mission("ch1_operation_wallclimber")["score_profile"]["enemy_en_resist"], -0.35)
        self.assertEqual(get_mission("ch1_attack_the_watchpoint")["score_profile"]["enemy_en_resist"], -0.07)
        self.assertEqual(get_mission("ch1_destroy_the_weaponized_mining_ship")["score_profile"]["enemy_en_resist"], 0.21)

        # F-03: all 59/59 campaign missions have unique save_mission_ids from MissionParam.param
        # F-05: all 43/43 boss missions have enemy_en_resist (NpcParam + CharaInitParam)
        from backend.missions import MISSIONS_LIST
        all_sids = [sid for m in MISSIONS_LIST for sid in (m.get("save_mission_ids") or [])]
        self.assertEqual(len(MISSIONS_LIST), 59)
        self.assertEqual(sum(1 for m in MISSIONS_LIST if m.get("save_mission_ids")), len(MISSIONS_LIST))
        self.assertEqual(len(all_sids), len(set(all_sids)))
        boss_ms = [m for m in MISSIONS_LIST if m.get("boss")]
        self.assertEqual(len(boss_ms), 43)
        self.assertEqual(sum(1 for m in boss_ms if "enemy_en_resist" in (m.get("score_profile") or {})), 43)

        # D-02: parts_data.json provides BulletSpeed (87/107 units) exposed as _bullet_speed
        self.assertGreater(CATALOG.get("Unit", "LR-037 HARRIS")["_bullet_speed"], 2000.0)
        self.assertEqual(CATALOG.get("Unit", "WB-0000 BAD COOK")["_bullet_speed"], 828.0)
        slow_build = {**base_b, "rightArm": "DF-BA-06 XUAN-GE"}
        an_slow = analyze_build(slow_build, compute_ac_stats(slow_build), mission={"recommended_traits": ["aerial_mobility"]})
        self.assertTrue(any("bulletspeed" in i["text"].lower() for i in an_slow["issues"]))

        # D-04: exact EquipParamWeapon overheat delay/scale wired for ORBT & HUXLEY
        orbt = CATALOG.get("Unit", "45-091 ORBT")
        hux = CATALOG.get("Unit", "BO-044 HUXLEY")
        self.assertEqual(orbt["OverheatCoolingDelay"], 1.6)
        self.assertEqual(orbt["OverheatCoolingScale"], 0.85)
        self.assertEqual(hux["OverheatCoolingDelay"], 1.6)
        self.assertEqual(hux["OverheatCoolingScale"], 0.85)

        # Regulation 1.09 audit fixes: TotalRounds, BulletCost, Overheat params, MissionParam S-Rank metadata
        self.assertEqual(CATALOG.get("Unit", "LITTLE GEM")["TotalRounds"], 36)
        self.assertEqual(CATALOG.get("Unit", "FASAN/60E")["TotalRounds"], 39)
        self.assertEqual(CATALOG.get("Unit", "VP-60LCS")["TotalRounds"], 57)
        self.assertEqual(CATALOG.get("Unit", "VP-60LCD")["TotalRounds"], 54)
        self.assertEqual(CATALOG.get("Unit", "VE-60SNA")["_bullet_cost"], 800)
        self.assertEqual(CATALOG.get("Unit", "PB-033M ASHMEAD")["_bullet_cost"], 0)
        self.assertEqual(CATALOG.get("Unit", "VP-66LR")["OverheatCoolingScale"], 0.85)
        from backend.missions import summarize_mission
        self.assertTrue(all(isinstance(m.get("base_reward"), int) and m["base_reward"] >= 0 for m in MISSIONS_LIST))
        balt_sum = summarize_mission(get_mission("ch1_attack_the_watchpoint"))
        self.assertEqual(balt_sum["base_reward"], 380000)
        self.assertGreater(balt_sum["s_rank_threshold"], 0)

        # F-02: COAM prices & shop unlock chapters from EquipmentLineupParam.param (227/227 non-expansion)
        self.assertEqual(CATALOG.get("Head", "HD-011 MELANDER")["PriceCOAM"], 75000)
        self.assertEqual(CATALOG.get("Core", "BD-011 MELANDER")["PriceCOAM"], 195000)
        self.assertEqual(CATALOG.get("Unit", "SG-027 ZIMMERMAN")["PriceCOAM"], 115000)
        self.assertEqual(CATALOG.get("Unit", "VE-60SNA")["UnlockChapter"], 3)
        from backend.main import UpgradesRequest, api_upgrades
        up_ch1 = api_upgrades(UpgradesRequest(
            owned=DEMO_PRESETS["chapter1"]["owned"],
            preset="pve_auto",
            max_chapter=1,
            sort_by="value",
        ))
        self.assertIsNone(up_ch1["error"])
        for u in up_ch1["single_upgrades"]:
            self.assertEqual(u["unlock_chapter"], 1)
            self.assertIsNotNone(u["price_coam"])
        vals = [u["score_per_100k_coam"] for u in up_ch1["single_upgrades"] if u["score_per_100k_coam"] is not None]
        self.assertEqual(vals, sorted(vals, reverse=True))

    def test_audit_fixes_ngp_shop_value_tank_melee_and_fast_stats(self) -> None:
        import inspect
        from backend.missions import MISSIONS_LIST
        from backend.optimizer import optimize_builds
        from backend.upgrades import compute_shop_upgrades
        from backend.save_parser import infer_mission_progress
        from backend.stats import normalize_os_tuning

        # 1. NG+ Ch.1 open (with NG Ch.5 cleared) + full inventory uses save_flags instead of falling back to Ch.5
        full_owned = DEMO_PRESETS["full"]["owned"]
        ng_ch1_id = next(m["save_mission_ids"][0] for m in MISSIONS_LIST if m["id"] == "ch1_illegal_entry")
        ng_ch5_id = next(m["save_mission_ids"][0] for m in MISSIONS_LIST if m["ng_cycle"] == "NG" and m["chapter"] == 5)
        mp_ngp = infer_mission_progress({ng_ch5_id: 0x13, ng_ch1_id: 0}, {}, full_owned)
        self.assertEqual(mp_ngp["detection_mode"], "save_flags")
        self.assertEqual(mp_ngp["recommended_mission_id"], "ch1_illegal_entry")

        # NG+ mission cleared without open_list stays in NG+ cycle rather than falling back to Ch.5
        ngp_cleared = next(m for m in MISSIONS_LIST if m["ng_cycle"] == "NG+")
        mp_ngp_after = infer_mission_progress({ngp_cleared["save_mission_ids"][0]: 0x13}, {}, full_owned)
        self.assertEqual(mp_ngp_after["detection_mode"], "save_flags")
        rec_m = next(m for m in MISSIONS_LIST if m["id"] == mp_ngp_after["recommended_mission_id"])
        self.assertEqual(rec_m["ng_cycle"], "NG+")

        # 2. Non-shop parts (reward_or_loghunt / hidden_or_special) never expose shop price or score_per_100k_coam
        up_err = compute_shop_upgrades(DEMO_PRESETS["chapter1"]["owned"], archetype="not_a_real_archetype")
        self.assertEqual(up_err["combo_upgrades"], [])
        self.assertEqual(up_err["single_upgrades"], [])
        up_all = compute_shop_upgrades(DEMO_PRESETS["chapter1"]["owned"], preset_id="pve_auto", sort_by="value")
        self.assertIsNone(up_all["error"])
        for u in up_all["single_upgrades"]:
            if u["unlock_source"] != "shop":
                self.assertIsNone(u["price_coam"])
                self.assertIsNone(u["score_per_100k_coam"])
        cvals = [c["score_per_100k_coam"] for c in up_all["combo_upgrades"] if c["score_per_100k_coam"] is not None]
        self.assertEqual(cvals, sorted(cvals, reverse=True))

        # 3. optimize_builds drops unused max_chapter / sort_by params
        sig_params = inspect.signature(optimize_builds).parameters
        self.assertNotIn("max_chapter", sig_params)
        self.assertNotIn("sort_by", sig_params)

        # 4. compute_ac_stats fast path matches full path (minus fcsRangeWarning)
        b = DEMO_PRESETS["midgame"]["equipped"]
        os_t = normalize_os_tuning({"kinetic": 3, "mitigation": 5})
        st_full = compute_ac_stats(b, os_t)
        st_fast = compute_ac_stats(b, os_t, _pre_normalized_os=True, _skip_warnings=True)
        self.assertNotIn("fcsRangeWarning", st_fast)
        self.assertEqual({k: v for k, v in st_full.items() if k != "fcsRangeWarning"}, st_fast)
        # Tank legs expose non-zero meleeBoost from legs MeleeAttackThrust
        tank_b = {**DEMO_PRESETS["full"]["equipped"], "legs": "LG-022T BORNEMISSZA", "booster": "(NOTHING)"}
        self.assertGreater(compute_ac_stats(tank_b)["meleeBoost"], 0.0)

    def test_ponytail_audit_review_fixes(self) -> None:
        import math
        from backend.save_parser import _extract_user_data0
        from backend.stats import CATALOG, LOW_FIREARM_SPEC_THRESHOLD, analyze_build, compute_ac_stats, is_arm_range_mismatch

        # #2 Overheat reload uses consistent full-overheat cycle matching ReloadTimeOverheat
        for name in ("VE-60LCA", "FASAN/60E", "VE-66LRB", "IA-C01W1: NEBULA"):
            u = CATALOG.get("Unit", name)
            rf = float(u["RapidFire"])
            cool = float(u["Cooling"])
            cd = float(u["CoolingDelay"])
            hps = float(u["ATKHeatBuildup"]) - max(0.0, 1.0 / rf - cd) * cool
            oh_delay = float(u["OverheatCoolingDelay"])
            oh_scale = float(u["OverheatCoolingScale"])
            shots = math.ceil(1000.0 / hps)
            full_oh_reload = oh_delay + 1000.0 / (cool * oh_scale)
            cat_rto = float(u["ReloadTimeOverheat"])
            self.assertAlmostEqual(full_oh_reload, cat_rto, delta=0.25)
            atk = float(u["AttackPower"][0]) * float(u["AttackPower"][1]) if isinstance(u["AttackPower"], list) else float(u["AttackPower"])
            expected_dps = (shots * atk) / (cat_rto + (shots - 1) / rf)
            self.assertAlmostEqual(u["_dps"], expected_dps, delta=0.5)

        # #3 optimize_builds clamps top_k directly (and keeps fcsRangeWarning in returned stats)
        r0 = optimize_builds(DEMO_PRESETS["chapter1"]["owned"], top_k=0)
        self.assertIsNone(r0["error"])
        self.assertEqual(len(r0["builds"]), 1)
        self.assertIn("fcsRangeWarning", r0["builds"][0]["stats"])

        # #4 TIAN-LAO (FirearmSpec=76) triggers diagnosis warning matching scoring threshold (< 80)
        self.assertEqual(LOW_FIREARM_SPEC_THRESHOLD, 80)
        tian_lao_b = {**DEMO_PRESETS["midgame"]["equipped"], "arms": "DF-AR-09 TIAN-LAO", "leftArm": "RF-024 TURNER"}
        tl_st = compute_ac_stats(tian_lao_b)
        tl_an = analyze_build(tian_lao_b, tl_st)
        self.assertTrue(any("Firearm Spec" in it["text"] for it in tl_an["issues"]))

        # #6 Invalid fast-path returns early without offensive/derived keys
        heavy_bad = {**DEMO_PRESETS["chapter1"]["equipped"], "generator": "AG-J-098 JOSO", "rightBack": "VE-60LCA", "leftBack": "VE-60LCA"}
        bad_fast = compute_ac_stats(heavy_bad, _skip_warnings=True)
        self.assertFalse(bad_fast["valid"])
        self.assertNotIn("dps", bad_fast)

        # #9 Shared arm-range-mismatch helper & #10 unused keys removed
        self.assertTrue(is_arm_range_mismatch(CATALOG.get("Unit", "WR-0777 SWEET SIXTEEN"), CATALOG.get("Unit", "VE-66LRA")))
        self.assertFalse(is_arm_range_mismatch(CATALOG.get("Unit", "SG-027 ZIMMERMAN"), CATALOG.get("Unit", "PB-033M ASHMEAD")))
        ok_st = compute_ac_stats(DEMO_PRESETS["chapter1"]["equipped"])
        self.assertIn("enRechargeDelay", ok_st)
        for dead_key in ("coreBoosterEffAdj", "avgWeaponRange"):
            self.assertNotIn(dead_key, ok_st)

        # #17 Reject BND4 data_off overlapping the header (< 0x60)
        import struct
        buf = bytearray(0x80)
        buf[:4] = b"BND4"
        struct.pack_into("<i", buf, 0x0C, 1)
        struct.pack_into("<qI", buf, 0x40 + 8, 0x20, 0x20)
        with self.assertRaises(ValueError):
            _extract_user_data0(bytes(buf))

    def test_reports_mechanics_and_heuristics(self) -> None:
        from backend.stats import _fcs_range_warning, classify_archetype

        # 1. Lightweight breakpoint is 62,500 (aligned with BOOST_BP & Patch 1.03.1+)
        light_b = {
            "rightArm": "HG-003 COQUILLETT", "leftArm": "HG-003 COQUILLETT",
            "rightBack": None, "leftBack": None,
            "head": "EL-TH-10 FIRMEZA", "core": "EL-TC-10 FIRMEZA",
            "arms": "EL-TA-10 FIRMEZA", "legs": "EL-TL-10 FIRMEZA",
            "booster": "ALULA/21E", "fcs": "FC-006 ABBOT",
            "generator": "VP-20S", "expansion": "PULSE ARMOR",
        }
        st_light = compute_ac_stats(light_b)
        self.assertLess(st_light["totalWeight"], 62500)
        self.assertEqual(st_light["weightClass"], "Lightweight")

        # Find a real build between 62,500 and 65,000
        mid_b = {
            "rightArm": "RF-024 TURNER", "leftArm": "RF-024 TURNER",
            "rightBack": "BML-G1/P20MLT-04", "leftBack": "BML-G1/P20MLT-04",
            "head": "HD-011 MELANDER", "core": "BD-012 MELANDER C3",
            "arms": "AR-011 MELANDER", "legs": "LG-012 MELANDER C3",
            "booster": "ALULA/21E", "fcs": "FC-006 ABBOT",
            "generator": "VP-20S", "expansion": "PULSE ARMOR",
        }
        st_mid = compute_ac_stats(mid_b)
        self.assertGreaterEqual(st_mid["totalWeight"], 62500)
        self.assertLess(st_mid["totalWeight"], 65000)
        self.assertEqual(st_mid["weightClass"], "Midweight")

        # 2. HUXLEY & ORBT use 6 salvos per overheat cycle (both are in SINGLE_BULLET_RAPID_FIRE_UNITS)
        orbt = CATALOG.get("Unit", "45-091 ORBT")
        hux = CATALOG.get("Unit", "BO-044 HUXLEY")
        self.assertAlmostEqual(orbt["_dps"], 2592.0 / (5.0 / (1.0 / 3.0) + 1.6 + 1000.0 / (145.0 * 0.85)), places=1)
        self.assertAlmostEqual(hux["_dps"], 1344.0 / (5.0 / (5.6 / 8.0) + 1.6 + 1000.0 / (95.0 * 0.85)), places=1)

        # 3. One-shot weapons exempt from continuous recoil buildup load
        for name in ("SG-027 ZIMMERMAN", "SG-026 HALDEMAN", "WR-0777 SWEET SIXTEEN"):
            self.assertEqual(CATALOG.get("Unit", name)["_recoil_load"], 0.0)

        # 4. Close-range cutoff is 130m (135m counts as mid)
        syn_135 = {"_is_homing": False, "_is_melee": False, "_range": 135.0, "_dps": 300.0, "_acc_ips": 100.0, "Description": "Rifle"}
        fcs_slt = CATALOG.get("FCS", "FCS-G2/P10SLT")
        warn_135 = _fcs_range_warning(fcs_slt, [syn_135])
        self.assertIsNotNone(warn_135)
        self.assertIn("Mid-range", warn_135)

        # 5. >390m Intercept warning
        syn_410 = {"_is_homing": False, "_is_melee": False, "_range": 410.0, "_dps": 300.0, "_acc_ips": 100.0, "Description": "Rifle"}
        warn_410 = _fcs_range_warning(CATALOG.get("FCS", "VE-21B"), [syn_410])
        self.assertIsNotNone(warn_410)
        self.assertIn("390m", warn_410)

        # 6. Flamethrower exempt from FCS close-range warning (FightinCowboy #18 Chef)
        chef_b = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightArm": "WB-0000 BAD COOK", "leftArm": "WB-0000 BAD COOK",
            "rightBack": "Vvc-700LD", "leftBack": "Vvc-700LD",
            "fcs": "FCS-G2/P10SLT",
        }
        st_chef = compute_ac_stats(chef_b)
        self.assertIsNone(st_chef["fcsRangeWarning"])
        self.assertNotEqual(classify_archetype(st_chef), "missile_kite")

        # 7. Mixed-tracking exemption (P10SLT + NACHTREIHER/46E + homing weapon, Chrightt #7)
        hunter_b = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightArm": "MA-J-200 RANSETSU-RF", "leftArm": "MA-J-200 RANSETSU-RF",
            "rightBack": "BML-G1/P20MLT-04", "leftBack": "BML-G1/P20MLT-04",
            "arms": "NACHTREIHER/46E", "fcs": "FCS-G2/P10SLT",
        }
        self.assertIsNone(compute_ac_stats(hunter_b)["fcsRangeWarning"])

        # 8. True missile-dominant build remains missile_kite
        kite_b = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightArm": "WS-5000 APERITIF", "leftArm": "WS-5000 APERITIF",
            "rightBack": "BML-G1/P20MLT-04", "leftBack": "BML-G1/P20MLT-04",
            "legs": "EL-TL-10 FIRMEZA",
        }
        self.assertEqual(classify_archetype(compute_ac_stats(kite_b)), "missile_kite")

        # 9. AURORA scales damage (1.25x) AND reload time (0.5x), while FCS lock time stays separate
        aurora_base = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightArm": None, "leftArm": None,
            "rightBack": "IA-C01W3: AURORA", "leftBack": None,
            "generator": "VP-20C",  # spec 100
        }
        aurora_ve20b = {**aurora_base, "generator": "VE-20B"}
        fcs_ml = CATALOG.get("FCS", aurora_base["fcs"])["MissileLockCorrection"]
        ml_mult = max(0.25, 2.0 - fcs_ml / 100.0)
        expected_ratio = 1.25 * (5.5 + 3.3 * ml_mult) / (2.75 + 3.3 * ml_mult)
        dps_100 = compute_ac_stats(aurora_base)["dps"]
        dps_150 = compute_ac_stats(aurora_ve20b)["dps"]
        self.assertAlmostEqual(dps_150 / dps_100, expected_ratio, places=2)

        # 10. Charge Energy Load peak calculation (never divides by zero even on shortfall)
        chg_b = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightArm": "VP-66LR", "leftArm": None,
            "rightBack": "VE-60LCA", "leftBack": None,
            "generator": "VE-20C",
        }
        st_chg = compute_ac_stats(chg_b)
        self.assertEqual(st_chg["enChargeEnLoadPeak"], 240)
        self.assertLessEqual(st_chg["enChargeSupplyEff"], st_chg["enSupplyEfficiency"])

        chg_short = {**chg_b, "generator": "AG-J-098 JOSO"}
        st_short = compute_ac_stats(chg_short)
        self.assertGreater(st_short["enChargeSupplyEff"], 0)

        # 11. WLT 001 +254 EN tip, Coral core tip (LAMMERGEIER/40F), Melee thrust tip (GRIDWALKER), Tetrapod hover caveat, SHAO-WEI note
        wlt_b = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightArm": "RF-024 TURNER", "leftArm": "RF-024 TURNER",
            "rightBack": "VP-60LCS", "leftBack": "VP-60LCS",
            "fcs": "IB-C03F: WLT 001", "generator": "VE-20B",
        }
        wlt_st = compute_ac_stats(wlt_b)
        wlt_an = analyze_build(wlt_b, wlt_st)
        all_txt = " ".join(i["text"] for i in wlt_an["issues"])
        self.assertLess(wlt_st["enSupplyEfficiency"], 4000)
        self.assertIn("P05", all_txt)

        coral_b = {**DEMO_PRESETS["full"]["equipped"], "core": "BD-011 MELANDER", "generator": "IB-C03G: NGI 000"}
        coral_txt = " ".join(i["text"] for i in analyze_build(coral_b, compute_ac_stats(coral_b))["issues"])
        self.assertIn("LAMMERGEIER/40F", coral_txt)

        mel_b = {**DEMO_PRESETS["full"]["equipped"], "leftArm": "HI-32: BU-TT/A", "legs": "LG-011 MELANDER", "booster": "BST-G1/P10"}
        mel_txt = " ".join(i["text"] for i in analyze_build(mel_b, compute_ac_stats(mel_b))["issues"])
        self.assertIn("GRIDWALKER", mel_txt)

        tetra_b = {
            **DEMO_PRESETS["full"]["equipped"],
            "legs": "LG-033M VERRILL",
            "rightBack": "VE-60SNA", "leftBack": "VE-60SNA",
        }
        tetra_str = " ".join(analyze_build(tetra_b, compute_ac_stats(tetra_b))["strengths"])
        self.assertIn("hover", tetra_str.lower())

        shao_b = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightArm": "RF-024 TURNER", "leftArm": None,
            "rightBack": "DF-GA-09 SHAO-WEI", "leftBack": None,
            "arms": "VE-46A",
        }
        # WRECKER (232) triggers the SHAO-WEI overspend tip; NACHTREIHER (52) does not
        shao_wrecker = {**shao_b, "arms": "AC-3000 WRECKER"}
        self.assertIn("saturates Recoil Control", " ".join(i["text"] for i in analyze_build(shao_wrecker, compute_ac_stats(shao_wrecker))["issues"]))
        shao_nacht = {**shao_b, "arms": "NACHTREIHER/46E"}
        self.assertNotIn("saturates Recoil Control", " ".join(i["text"] for i in analyze_build(shao_nacht, compute_ac_stats(shao_nacht))["issues"]))

    def test_groups_1_and_2_deep_mechanics(self) -> None:
        from backend.upgrades import compute_shop_upgrades

        base = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightArm": None, "leftArm": None, "rightBack": None, "leftBack": None,
        }

        # 1. MissileLockCorrection scales real HomingLockTime (Trueno: 4.2s rel + 4.2s lock + lock_delay)
        trueno_slt = {**base, "rightBack": "EL-PW-01 TRUENO", "fcs": "FCS-G2/P10SLT"}  # corr 128 -> 0.72x lock
        trueno_oce = {**base, "rightBack": "EL-PW-01 TRUENO", "fcs": "IA-C01F: OCELLUS"}  # corr 45 -> 1.55x lock
        dps_slt = compute_ac_stats(trueno_slt)["dps"]
        dps_oce = compute_ac_stats(trueno_oce)["dps"]
        self.assertGreater(dps_slt / dps_oce, 1.45)

        # 2. EN Firearm Spec scales ChargeTime for EN charge weapons (VP-66LR)
        lr_20c = {**base, "rightArm": "VP-66LR", "generator": "VP-20C"}   # spec 100
        lr_20b = {**base, "rightArm": "VP-66LR", "generator": "VE-20B"}   # spec 150 -> faster charge + 1.25x dmg
        self.assertGreater(compute_ac_stats(lr_20b)["bestChargeDirectDps"], compute_ac_stats(lr_20c)["bestChargeDirectDps"] * 1.4)

        # 3. 2-stage FullChg* (KRSV, WLT 011) scales FullChgTime with EN Firearm Spec on KRSV
        krsv_20c = {**base, "rightArm": "44-142 KRSV", "generator": "VP-20C"}
        krsv_20b = {**base, "rightArm": "44-142 KRSV", "generator": "VE-20B"}
        st_krsv = compute_ac_stats(krsv_20b)
        self.assertGreater(st_krsv["bestChargeDirectDps"], compute_ac_stats(krsv_20c)["bestChargeDirectDps"] * 1.35)
        self.assertIn("2-stage", " ".join(i["text"] for i in analyze_build(krsv_20b, st_krsv)["issues"]))

        # 4. Coral defense-ignore & AdditionalEffect (Burn / Shock)
        coral_b = {**base, "rightArm": "IA-C01W6: NB-REDSHIFT"}
        st_cor = compute_ac_stats(coral_b)
        self.assertEqual(st_cor["coralWeaponCount"], 1)
        self.assertIn("coral", " ".join(analyze_build(coral_b, st_cor)["strengths"]).lower())

        burn_b = {**base, "rightArm": "WB-0000 BAD COOK"}
        self.assertTrue(compute_ac_stats(burn_b)["hasBurn"])
        self.assertIn("burn", " ".join(analyze_build(burn_b, compute_ac_stats(burn_b))["strengths"]).lower())

        shock_b = {**base, "rightArm": "VP-66EG"}
        self.assertTrue(compute_ac_stats(shock_b)["hasShock"])
        self.assertIn("shock", " ".join(i["text"] for i in analyze_build(shock_b, compute_ac_stats(shock_b))["issues"]).lower())

        # 5. Booster traps (ALULA stretched QB reload, MULE+Tetra, GILLS light, 12345 <90k)
        alula_heavy = {**base, "legs": "LG-011 MELANDER", "core": "VE-40A", "booster": "ALULA/21E", "rightBack": "VE-60SNA", "leftBack": "VE-60SNA"}
        st_ah = compute_ac_stats(alula_heavy)
        self.assertIn("ideal", " ".join(i["text"] for i in analyze_build(alula_heavy, st_ah)["issues"]).lower())

        mule_tetra = {**base, "legs": "VP-424", "booster": "BC-0400 MULE"}
        self.assertIn("mule", " ".join(i["text"] for i in analyze_build(mule_tetra, compute_ac_stats(mule_tetra))["issues"]).lower())

        gills_light = {**base, "legs": "EL-TL-10 FIRMEZA", "core": "NACHTREIHER/40E", "arms": "EL-TA-10 FIRMEZA", "booster": "IA-C01B: GILLS"}
        self.assertIn("gills", " ".join(i["text"] for i in analyze_build(gills_light, compute_ac_stats(gills_light))["issues"]).lower())

        b12345 = {**base, "legs": "LG-011 MELANDER", "booster": "BC-0600 12345"}
        self.assertIn("12345", " ".join(i["text"] for i in analyze_build(b12345, compute_ac_stats(b12345))["issues"]))

        # 6. Core/Head traps (TIAN-QIANG SupplyAdj=70, ORBITER, JOSO, Scan CD >= 10s, SystemRecovery < 85)
        tq_b = {**base, "core": "DF-BD-08 TIAN-QIANG"}
        self.assertIn("supply adj", " ".join(i["text"] for i in analyze_build(tq_b, compute_ac_stats(tq_b))["issues"]).lower())

        orb_b = {**base, "core": "CC-2000 ORBITER"}
        self.assertIn("vp-40s", " ".join(i["text"] for i in analyze_build(orb_b, compute_ac_stats(orb_b))["issues"]).lower())

        joso_b = {**base, "generator": "AG-J-098 JOSO"}
        self.assertIn("ve-20a", " ".join(i["text"] for i in analyze_build(joso_b, compute_ac_stats(joso_b))["issues"]).lower())

        scan_b = {**base, "head": "HC-3000 WRECKER", "rightBack": "EL-PW-01 TRUENO"}
        self.assertIn("scan", " ".join(i["text"] for i in analyze_build(scan_b, compute_ac_stats(scan_b))["issues"]).lower())

        # 7. Shield diagnostics (VE-61PSA QB reset, NGI 028 Quad+charge drop, standard 180°)
        psa_b = {**base, "leftBack": "VE-61PSA"}
        self.assertIn("4s", " ".join(i["text"] for i in analyze_build(psa_b, compute_ac_stats(psa_b))["issues"]))

        ngi_quad_chg = {**base, "legs": "VP-424", "leftBack": "IB-C03W4: NGI 028", "rightArm": "VP-66LR"}
        self.assertIn("drops during charged shots", " ".join(i["text"] for i in analyze_build(ngi_quad_chg, compute_ac_stats(ngi_quad_chg))["issues"]))

        std_sh = {**base, "leftBack": "VP-61PS", "leftArm": "HI-32: BU-TT/A"}
        self.assertIn("180°", " ".join(i["text"] for i in analyze_build(std_sh, compute_ac_stats(std_sh))["issues"]))

        # 8. Missile/launcher caveats (706PM, MLT-10, Delivery Boy, P29CNT, EULE/60D)
        for part, kw in (
            ("Vvc-706PM", "703pm"),
            ("BML-G2/P05MLT-10", "10th"),
            ("WR-0999 DELIVERY BOY", "flyover"),
            ("BML-G1/P29CNT", "manual-aim"),
            ("EULE/60D", "blocks your own"),
        ):
            mb = {**base, "rightBack": part}
            txt = " ".join(i["text"] for i in analyze_build(mb, compute_ac_stats(mb))["issues"]).lower()
            self.assertIn(kw, txt, f"Expected '{kw}' for {part}, got: {txt}")

        # 9. Deadweight exact kg delta & owned 1-part swap suggestions
        dw_b = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightArm": "RF-024 TURNER", "leftArm": "RF-024 TURNER",
            "rightBack": "VE-60SNA", "leftBack": "VE-60SNA",
            "head": "HD-033M VERRILL", "core": "NACHTREIHER/40E",
            "arms": "AR-011 MELANDER", "legs": "LG-011 MELANDER",
            "generator": "VP-20D",
        }
        dw_st = compute_ac_stats(dw_b)
        self.assertTrue(dw_st["isDeadweight"], f"Expected deadweight 75k-80k, got {dw_st['totalWeight']}")
        dw_txt = " ".join(i["text"] for i in analyze_build(dw_b, dw_st)["issues"])
        self.assertIn("drop ", dw_txt)

        subopt = {**DEMO_PRESETS["chapter1"]["equipped"], "generator": "AG-J-098 JOSO"}
        up_res = compute_shop_upgrades(DEMO_PRESETS["chapter1"]["owned"], current_build=subopt)
        self.assertIn("owned_swaps", up_res)
        self.assertGreater(len(up_res["owned_swaps"]), 0)
        self.assertTrue(all(sw["score_delta"] >= 1.0 for sw in up_res["owned_swaps"]))
        self.assertEqual(up_res["owned_swaps"][0]["to_part"], "BML-G1/P31DUO-02")

        # 10. Second-pass audit fixes (A1-A6 & B1-B5)
        from backend.scoring import resolve_weights, score_build

        # A2: No self-contradicting Output Adj core tip when already wearing HAL 826
        ns_b = {
            **base,
            "rightArm": "VP-66LS", "leftArm": "MAJESTIC",
            "rightBack": "IA-C01W3: AURORA", "leftBack": "IA-C01W3: AURORA",
            "head": "VE-44B", "core": "IB-C03C: HAL 826", "arms": "NACHTREIHER/46E",
            "legs": "LG-011 MELANDER", "booster": "IA-C01B: GILLS",
            "fcs": "FCS-G2/P10SLT", "generator": "VE-20B",
        }
        ns_an = analyze_build(ns_b, compute_ac_stats(ns_b))
        self.assertFalse(any("HAL 826, VE-40A" in i["text"] for i in ns_an["issues"]))

        # A3: PFAU/66D and WS-5001 SOUP scale with MissileLockCorrection
        for hname in ("PFAU/66D", "WS-5001 SOUP"):
            slot = "rightArm" if hname == "PFAU/66D" else "rightBack"
            d_slt = compute_ac_stats({**base, slot: hname, "fcs": "FCS-G2/P10SLT"})["dps"]
            d_oce = compute_ac_stats({**base, slot: hname, "fcs": "IA-C01F: OCELLUS"})["dps"]
            self.assertGreater(d_slt, d_oce, f"{hname} should fire faster with P10SLT than OCELLUS")

        # A4: Overheating charge shots use catalog ReloadTimeOverheat (KRSV 8.93s); non-overheat Curtis cools 550/155 + 0.6s
        self.assertAlmostEqual(CATALOG.get("Unit", "44-142 KRSV")["_fc_cool_cycle"], 8.93, places=2)
        self.assertAlmostEqual(CATALOG.get("Unit", "LR-036 CURTIS")["_chg_cool_cycle"], 0.6 + 550.0 / 155.0, places=2)

        # A5: KRSV counts as low ammo because 160 / 20 = 8 full charges (<= 10)
        self.assertTrue(CATALOG.get("Unit", "44-142 KRSV")["_is_low_ammo"])

        # A6: Close-range high-recoil build (Glimmer VP-66EG) skips mid-range recoil spread tip
        glim_b = {
            **base,
            "rightArm": "VP-66EG", "leftArm": "VP-66EG",
            "arms": "AR-011 MELANDER", "fcs": "IA-C01F: OCELLUS",
        }
        glim_st = compute_ac_stats(glim_b)
        self.assertEqual(glim_st["primaryRangeBand"], "close")
        self.assertFalse(any("may spread at mid range" in i["text"] for i in analyze_build(glim_b, glim_st)["issues"]))

        # B5: shieldMitigation blends IGDamageMitigation (VP-61PB > raw 35%)
        pb_st = compute_ac_stats({**base, "leftBack": "VP-61PB"})
        self.assertAlmostEqual(pb_st["shieldMitigation"], 0.65 * 35.0 + 0.35 * 96.0, places=1)

        # B1-B4: scoring.py reflects enChargeSupplyEff, abSpeed (Heavy), goodChargeCount, scanStandbyTime
        w = resolve_weights("pve_auto")
        sc_ok = score_build({**pb_st, "enChargeEnLoadPeak": 200, "enChargeSupplyEff": 5000}, w)
        sc_stall = score_build({**pb_st, "enChargeEnLoadPeak": 200, "enChargeSupplyEff": 100}, w)
        self.assertGreater(sc_ok, sc_stall)

        sc_scan_fast = score_build({**pb_st, "homingWeaponCount": 2, "scanStandbyTime": 3.6}, w)
        sc_scan_slow = score_build({**pb_st, "homingWeaponCount": 2, "scanStandbyTime": 12.0}, w)
        self.assertGreater(sc_scan_fast, sc_scan_slow)

        sc_ab_fast = score_build({**pb_st, "totalWeight": 85000, "abSpeed": 500.0, "maxABDuration": 6.0}, w)
        sc_ab_slow = score_build({**pb_st, "totalWeight": 85000, "abSpeed": 380.0, "maxABDuration": 3.0}, w)
        self.assertGreater(sc_ab_fast, sc_ab_slow)

    def test_round1_audit_fixes(self) -> None:
        from backend.missions import get_mission
        from backend.scoring import _explain_build, resolve_weights, score_build
        from backend.upgrades import compute_shop_upgrades

        base = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightArm": None, "leftArm": None, "rightBack": None, "leftBack": None,
        }

        # 1. Burst/auto per-bullet recoil, continuous DUCKETT/HARRIS recoil, Flamethrower excluded
        self.assertAlmostEqual(CATALOG.get("Unit", "MA-E-210 ETSUJIN")["_recoil_load"], 24.3, places=1)
        self.assertAlmostEqual(CATALOG.get("Unit", "MA-E-211 SAMPU")["_recoil_load"], 76.5, places=1)
        self.assertAlmostEqual(CATALOG.get("Unit", "MA-J-201 RANSETSU-AR")["_recoil_load"], 22.4, places=1)
        self.assertGreater(CATALOG.get("Unit", "HG-004 DUCKETT")["_recoil_load"], CATALOG.get("Unit", "HG-003 COQUILLETT")["_recoil_load"])
        self.assertAlmostEqual(CATALOG.get("Unit", "LR-037 HARRIS")["_recoil_load"], 45.5, places=1)
        self.assertEqual(CATALOG.get("Unit", "WB-0000 BAD COOK")["_recoil_load"], 0.0)

        # 2. SHAO-WEI skips recoil penalty/tip contradiction
        shao_eph = {
            **base,
            "rightArm": "EL-PW-00 VIENTO", "leftArm": "EL-PW-00 VIENTO",
            "rightBack": "DF-GA-09 SHAO-WEI", "leftBack": "DF-GA-09 SHAO-WEI",
            "arms": "IA-C01A: EPHEMERA",
        }
        shao_st = compute_ac_stats(shao_eph)
        self.assertTrue(shao_st["hasShaoWei"])
        self.assertFalse(any("may spread at mid range" in i["text"] for i in analyze_build(shao_eph, shao_st)["issues"]))
        w = resolve_weights("pve_auto")
        sc_no_sw = score_build({**shao_st, "hasShaoWei": False, "recoilLoad": 250.0, "armsRecoilControl": 100}, w)
        sc_with_sw = score_build({**shao_st, "hasShaoWei": True, "recoilLoad": 250.0, "armsRecoilControl": 100}, w)
        self.assertGreater(sc_with_sw, sc_no_sw)

        # 3. Flamethrower & Explosive Thrower excluded from trackingFirearmCount
        chef = {**base, "rightArm": "WB-0000 BAD COOK", "leftArm": "WB-0000 BAD COOK", "arms": "AA-J-123 BASHO"}
        chef_st = compute_ac_stats(chef)
        self.assertEqual(chef_st["trackingFirearmCount"], 0)
        self.assertFalse(any("Firearm Spec" in i["text"] for i in analyze_build(chef, chef_st)["issues"]))

        # 4. KRSV & WLT 011 stage-1 charge cooling uses ChgHeatBuildup instead of full overheat
        krsv = CATALOG.get("Unit", "44-142 KRSV")
        wlt = CATALOG.get("Unit", "IB-C03W1: WLT 011")
        self.assertAlmostEqual(krsv["_chg_cool_cycle"], 0.7 + 420.0 / 177.0, places=2)
        self.assertAlmostEqual(wlt["_chg_cool_cycle"], 1.0 + 660.0 / 190.0, places=2)

        # 5. enRechargeDelay exposed and low enSupplyEfficiency warned even on HAL 826
        self.assertIn("enRechargeDelay", chef_st)
        starved = {
            **base,
            "rightArm": "VP-66LS", "leftArm": "MAJESTIC",
            "rightBack": "IA-C01W3: AURORA", "leftBack": "IA-C01W3: AURORA",
            "head": "VE-44B", "core": "IB-C03C: HAL 826", "arms": "NACHTREIHER/46E",
            "legs": "LG-011 MELANDER", "booster": "IA-C01B: GILLS",
            "fcs": "FCS-G2/P10SLT", "generator": "VE-20B",
        }
        starved_st = compute_ac_stats(starved)
        starved_txt = " ".join(i["text"] for i in analyze_build(starved, starved_st)["issues"])
        self.assertLess(starved_st["enSupplyEfficiency"], 2200)
        self.assertIn("Tight EN margin", starved_txt)
        self.assertNotIn("HAL 826, VE-40A", starved_txt)

        # 6. Diagnostic wording & threshold fixes
        kas = {**base, "legs": "KASUAR/42Z", "rightBack": "VE-60SNA", "leftBack": "VE-60SNA", "generator": "DF-GN-08 SAN-TAI"}
        kas_txt = " ".join(i["text"] for i in analyze_build(kas, compute_ac_stats(kas))["issues"]).lower()
        self.assertIn("reverse-joint", kas_txt)
        self.assertNotIn("lowest leg load limit", kas_txt)

        joso_txt = " ".join(i["text"] for i in analyze_build({**base, "generator": "AG-J-098 JOSO"}, compute_ac_stats({**base, "generator": "AG-J-098 JOSO"}))["issues"]).lower()
        self.assertNotIn("strictly outclassed", joso_txt)

        b12345_92 = {**base, "legs": "DF-LG-08 TIAN-QIANG", "core": "VE-40A", "arms": "VE-46A", "head": "VE-44A", "booster": "BC-0600 12345", "rightBack": "VE-60SNA"}
        st_92 = compute_ac_stats(b12345_92)
        self.assertTrue(90000 <= st_92["totalWeight"] < 93500, f"got {st_92['totalWeight']}")
        self.assertIn("12345", " ".join(i["text"] for i in analyze_build(b12345_92, st_92)["issues"]))

        for msl in ("WR-0999 DELIVERY BOY", "Vvc-70VPM"):
            mb = {**base, "head": "HC-3000 WRECKER", "rightBack": msl}
            self.assertIn("scan", " ".join(i["text"] for i in analyze_build(mb, compute_ac_stats(mb))["issues"]).lower())

        ngi_txt = " ".join(i["text"] for i in analyze_build({**base, "leftBack": "IB-C03W4: NGI 028"}, compute_ac_stats({**base, "leftBack": "IB-C03W4: NGI 028"}))["issues"])
        self.assertIn("450", ngi_txt)

        std_gun_sh = {**base, "leftBack": "VP-61PS", "leftArm": "RF-024 TURNER"}
        self.assertIn("180°", " ".join(i["text"] for i in analyze_build(std_gun_sh, compute_ac_stats(std_gun_sh))["issues"]))

        p29_txt = " ".join(i["text"] for i in analyze_build({**base, "rightBack": "BML-G1/P29CNT"}, compute_ac_stats({**base, "rightBack": "BML-G1/P29CNT"}))["issues"])
        self.assertIn("before sub-missiles deploy", p29_txt)

        # 7. Tetrapod _explain_build includes "while hovering"
        tetra_b = {**base, "legs": "VP-424"}
        self.assertIn("while hovering", " ".join(_explain_build(tetra_b, compute_ac_stats(tetra_b), "pve_auto")))

        # 8. owned_swaps handles Tank booster="(NOTHING)" & blocks Weapon Bay duplicates
        tank_cur = {
            **DEMO_PRESETS["midgame"]["equipped"],
            "legs": "LG-022T BORNEMISSZA",
            "booster": "(NOTHING)",
        }
        tank_up = compute_shop_upgrades(DEMO_PRESETS["midgame"]["owned"], current_build=tank_cur)
        self.assertTrue(len(tank_up["owned_swaps"]) > 0 or tank_up["error"] is None)
        self.assertFalse(any(sw["slot"] == "legs" and sw["to_part"] == "LG-022T BORNEMISSZA" for sw in tank_up["owned_swaps"]))

        bay_cur = {
            **DEMO_PRESETS["chapter1"]["equipped"],
            "rightArm": "DF-BA-06 XUAN-GE", "leftArm": "RF-024 TURNER",
            "rightBack": "BML-G1/P20MLT-04", "leftBack": "BML-G1/P20MLT-04",
        }
        bay_up = compute_shop_upgrades(DEMO_PRESETS["chapter1"]["owned"], current_build=bay_cur, os_tuning={"weapon_bay": True})
        for sw in bay_up["owned_swaps"]:
            if sw["slot"] == "rightBack":
                self.assertNotEqual(sw["to_part"], bay_cur["rightArm"])
            if sw["slot"] == "leftBack":
                self.assertNotEqual(sw["to_part"], bay_cur["leftArm"])

        # 9. High enemy_en_resist missions exclude energy_spec from preferred_archetypes
        for mid in ("ch3_eliminate_the_enforcement_squads", "ch3_prevent_corporate_salvage_of_new_tech", "ch4_underground_exploration_depth_1", "ch5_destroy_the_drive_block"):
            self.assertNotIn("energy_spec", get_mission(mid)["preferred_archetypes"])

    def test_deep_audit_abc_fixes(self) -> None:
        from backend.missions import get_mission
        from backend.optimizer import optimize_builds
        from backend.scoring import resolve_weights, score_build

        base = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightArm": None, "leftArm": None, "rightBack": None, "leftBack": None,
        }

        # 1. VP-66LH per-bolt overheat heat (no longer inflated to 1558+ / 2343+)
        lh = CATALOG.get("Unit", "VP-66LH")
        self.assertLess(lh["_chg_direct_dps"], 900.0)
        lh_ve20b = compute_ac_stats({**base, "rightArm": "VP-66LH", "generator": "VE-20B"})
        self.assertLess(lh_ve20b["bestChargeDirectDps"], 1400.0)

        # 2. NGI 006 charge cycle includes HomingLockTime (4.9s) and scales with MLC
        ngi_unit = CATALOG.get("Unit", "IB-C03W3: NGI 006")
        self.assertAlmostEqual(ngi_unit["_chg_lock_time"], 4.9, places=2)
        self.assertLess(ngi_unit["_chg_direct_dps"], 430.0)
        ngi_slt = compute_ac_stats({**base, "rightBack": "IB-C03W3: NGI 006", "fcs": "FCS-G2/P10SLT"})
        ngi_oce = compute_ac_stats({**base, "rightBack": "IB-C03W3: NGI 006", "fcs": "IA-C01F: OCELLUS"})
        self.assertGreater(ngi_slt["bestChargeDirectDps"], ngi_oce["bestChargeDirectDps"])

        # 3. Dual HARRIS recoil triggers MELANDER C3 (102) and clears HAL 826 (125); close-range warns too
        h_mel = {**base, "rightArm": "LR-037 HARRIS", "leftArm": "LR-037 HARRIS", "arms": "AR-012 MELANDER C3"}
        h_hal = {**base, "rightArm": "LR-037 HARRIS", "leftArm": "LR-037 HARRIS", "arms": "IB-C03A: HAL 826"}
        self.assertTrue(any("recoil exceeds" in i["text"].lower() for i in analyze_build(h_mel, compute_ac_stats(h_mel))["issues"]))
        self.assertFalse(any("recoil exceeds" in i["text"].lower() for i in analyze_build(h_hal, compute_ac_stats(h_hal))["issues"]))
        d_mel = {**base, "rightArm": "HG-004 DUCKETT", "leftArm": "HG-004 DUCKETT", "arms": "AR-012 MELANDER C3"}
        self.assertTrue(any("recoil exceeds" in i["text"].lower() for i in analyze_build(d_mel, compute_ac_stats(d_mel))["issues"]))
        self.assertGreater(CATALOG.get("Unit", "DF-GA-08 HU-BEN")["_recoil_load"], CATALOG.get("Unit", "LR-037 HARRIS")["_recoil_load"])

        # 4. Non-tracking weapons excluded from trackingFirearmCount & FCS warning; pure missile ignores targetTracking
        ob = {**base, "rightArm": "WS-5000 APERITIF", "leftArm": "HI-32: BU-TT/A", "rightBack": "45-091 ORBT", "leftBack": "BO-044 HUXLEY", "arms": "AA-J-123 BASHO", "fcs": "FCS-G2/P10SLT"}
        ob_st = compute_ac_stats(ob)
        self.assertEqual(ob_st["trackingFirearmCount"], 0)
        nt_b = {**base, "rightArm": "WB-0000 BAD COOK", "leftArm": "DF-ET-09 TAI-YANG-SHOU", "rightBack": "VP-60LT", "leftBack": "MA-T-223 KYORIKU", "arms": "AA-J-123 BASHO", "fcs": "FCS-G2/P10SLT"}
        nt_st = compute_ac_stats(nt_b)
        self.assertEqual(nt_st["trackingFirearmCount"], 0)
        self.assertIsNone(nt_st["fcsRangeWarning"])
        w = resolve_weights("pve_auto")
        sc_pm_low = score_build({**ob_st, "trackingFirearmCount": 0, "targetTracking": 75.0}, w)
        sc_pm_hi = score_build({**ob_st, "trackingFirearmCount": 0, "targetTracking": 105.0}, w)
        self.assertEqual(sc_pm_low, sc_pm_hi)

        # 5. Coral Generator no longer penalized for low enSupplyEfficiency
        sc_cor_tight = score_build({**ob_st, "generatorType": "Coral", "enSupplyEfficiency": 1600}, w)
        sc_cor_hi = score_build({**ob_st, "generatorType": "Coral", "enSupplyEfficiency": 4000}, w)
        self.assertEqual(sc_cor_tight, sc_cor_hi)

        # 6. Wasted VE-20 on Coral-only & SAN-TAI penalty on MOONLIGHT
        rs = {**base, "rightArm": "IB-C03W1: WLT 011", "leftArm": "IA-C01W6: NB-REDSHIFT", "generator": "VE-20C"}
        self.assertIn("does NOT boost Coral", " ".join(i["text"] for i in analyze_build(rs, compute_ac_stats(rs))["issues"]))
        mm = {**base, "rightArm": "WS-5000 APERITIF", "leftArm": "IA-C01W2: MOONLIGHT", "rightBack": "EL-PW-01 TRUENO", "leftBack": "IA-C01W7: ML-REDSHIFT", "generator": "DF-GN-08 SAN-TAI"}
        self.assertIn("cuts Energy firearm damage", " ".join(i["text"] for i in analyze_build(mm, compute_ac_stats(mm))["issues"]))

        # 7. Charge EN drop tip triggers above 1500 floor when dropping steeply
        chg_drop = {
            **base,
            "rightArm": "VP-66LR", "leftArm": "VP-66LR", "rightBack": "VP-60LCS", "leftBack": "VE-60LCA",
            "head": "LAMMERGEIER/44F", "core": "IA-C01C: EPHEMERA", "arms": "AA-J-123 BASHO", "legs": "VE-42A",
            "generator": "VE-20C",
        }
        cd_st = compute_ac_stats(chg_drop)
        self.assertTrue(1500 <= cd_st["enChargeSupplyEff"] < 2200, f"got {cd_st['enChargeSupplyEff']}")
        self.assertIn("Holding weapon charge", " ".join(i["text"] for i in analyze_build(chg_drop, cd_st)["issues"]))

        # 8. Shield composite ranking & caveats (SU-TT/C > SU-Q5; SU-Q5 cooling; PA non-stack; high-PA impact)
        sh_scores = {
            n: CATALOG.get("Unit", n)["_shield_score"]
            for n in ("SI-29: SU-TT/C", "VP-61PB", "VP-61PS", "SI-27: SU-R8", "SI-24: SU-Q5")
        }
        self.assertGreater(sh_scores["SI-29: SU-TT/C"], sh_scores["SI-24: SU-Q5"])
        self.assertGreater(sh_scores["VP-61PS"], sh_scores["SI-24: SU-Q5"])
        suq5 = {**base, "leftBack": "SI-24: SU-Q5", "expansion": "PULSE ARMOR"}
        suq5_txt = " ".join(i["text"] for i in analyze_build(suq5, compute_ac_stats(suq5))["issues"])
        self.assertIn("cooling (88)", suq5_txt)
        self.assertIn("do NOT stack", suq5_txt)
        self.assertIn("high-PA pulse", suq5_txt)

        # 9. Orbit & SHAO-WEI combat caveats + DELIVERY BOY 0.50 + VP-60LCD close band + ATTACHE akimbo
        self.assertIn("auto-retract", " ".join(i["text"] for i in analyze_build(ob, ob_st)["issues"]))
        sw_b = {**base, "rightBack": "DF-GA-09 SHAO-WEI"}
        self.assertIn("pauses firing", " ".join(i["text"] for i in analyze_build(sw_b, compute_ac_stats(sw_b))["issues"]))
        self.assertAlmostEqual(CATALOG.get("Unit", "WR-0999 DELIVERY BOY")["_pve_hit_factor"], 0.50, places=2)
        self.assertEqual(CATALOG.get("Unit", "VP-60LCD")["_range_band"], "close")
        att_st = compute_ac_stats({**base, "rightArm": "WR-0555 ATTACHE", "leftArm": "WR-0555 ATTACHE"})
        self.assertTrue(att_st["akimboPair"])

        # 10. M43 infinite EN suppresses regen tips; M39 warns locked JAILBREAK; M10 stealth warns slow scan
        m43 = get_mission("ch5_breach_the_karman_line")
        self.assertTrue(m43.get("infinite_en"))
        m43_b = {**base, "core": "DF-BD-08 TIAN-QIANG", "generator": "AG-T-005 HOKUSHI"}
        m43_txt = " ".join(i["text"] for i in analyze_build(m43_b, compute_ac_stats(m43_b), mission=m43)["issues"])
        self.assertNotIn("Tight EN margin", m43_txt)
        self.assertNotIn("Generator Supply Adj", m43_txt)
        self.assertNotIn("HOKUSHI", m43_txt)

        m39_res = optimize_builds(None, mission_id="ch5_escape", top_k=1)
        self.assertTrue(any("JAILBREAK" in msg for msg in m39_res["mission_warnings"]))

        m10 = get_mission("ch1_investigate_baws_arsenal_no_2")
        m10_b = {**base, "head": "HC-3000 WRECKER"}
        self.assertIn("stealth", " ".join(i["text"] for i in analyze_build(m10_b, compute_ac_stats(m10_b), mission=m10)["issues"]).lower())

        # 11. HOKUSHI redline tip, TIAN-QIANG Booster Adj, and newly exposed Part C stats
        hok_b = {**base, "generator": "AG-T-005 HOKUSHI", "core": "DF-BD-08 TIAN-QIANG"}
        hok_st = compute_ac_stats(hok_b)
        hok_txt = " ".join(i["text"] for i in analyze_build(hok_b, hok_st)["issues"])
        self.assertIn("HOKUSHI", hok_txt)
        self.assertIn("Booster Efficiency Adj 76", hok_txt)
        for key in ("shieldScore", "upwardENConsumption", "meleeAtkENConsump", "jumpHeight", "jumpDistance", "scanDistance", "scanEffectDuration", "chgIdealRangeMax"):
            self.assertIn(key, hok_st)

    def test_round2_audit_fixes(self) -> None:
        from backend.optimizer import _select_frame_inner_for_weapons, _weapon_profile
        from backend.scoring import resolve_weights

        # 1. optimizer._weapon_profile tracks SHAO-WEI and avoids prioritizing RecoilControl arms
        wp_sw = _weapon_profile(("EL-PW-00 VIENTO", "EL-PW-00 VIENTO", "DF-GA-09 SHAO-WEI", "DF-GA-09 SHAO-WEI"))
        self.assertTrue(wp_sw["has_shao_wei"])
        cands = CATALOG.all_part_names_by_slot(weapon_bay=False)
        sel = _select_frame_inner_for_weapons(cands, wp_sw, "mid_kinetic", resolve_weights("pve_auto"))
        self.assertNotEqual(sel["arms"][0], "AC-3000 WRECKER")

        # 2. WLT 001 +254 EN tip fires between 4000 and 6000 EN Supply Efficiency
        base = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightArm": "RF-024 TURNER", "leftArm": "RF-024 TURNER",
            "rightBack": "BML-G1/P20MLT-04", "leftBack": "BML-G1/P20MLT-04",
            "fcs": "IB-C03F: WLT 001", "generator": "DF-GN-08 SAN-TAI",
            "core": "BD-011 MELANDER", "legs": "LG-011 MELANDER",
            "head": "HD-011 MELANDER", "arms": "AR-011 MELANDER",
        }
        wlt_st = compute_ac_stats(base)
        self.assertTrue(4000 <= wlt_st["enSupplyEfficiency"] < 6000, f"got {wlt_st['enSupplyEfficiency']}")
        self.assertIn("P05", " ".join(i["text"] for i in analyze_build(base, wlt_st)["issues"]))
        wlt_hi = {**base, "generator": "VP-20C"}
        wlt_hi_st = compute_ac_stats(wlt_hi)
        self.assertGreaterEqual(wlt_hi_st["enSupplyEfficiency"], 6000)
        self.assertNotIn("P05", " ".join(i["text"] for i in analyze_build(wlt_hi, wlt_hi_st)["issues"]))

        # 3. NGI 028 Tetrapod/Tank charged-shot drop warning has severity "warn" (survives tip truncation)
        ngi_quad = {
            "head": "HC-2000 FINDER EYE", "core": "CC-2000 ORBITER", "arms": "AC-2000 TOOL ARM",
            "legs": "VP-424", "booster": "BST-G1/P10", "fcs": "FCS-G1/P01", "generator": "AG-J-098 JOSO",
            "rightArm": "VP-66LR", "leftArm": "RF-024 TURNER", "rightBack": "BML-G1/P20MLT-04", "leftBack": "IB-C03W4: NGI 028",
            "expansion": "PULSE ARMOR",
        }
        ngi_issues = analyze_build(ngi_quad, compute_ac_stats(ngi_quad))["issues"]
        ngi_hits = [it for it in ngi_issues if "drops during charged shots" in it["text"]]
        self.assertEqual(len(ngi_hits), 1)
        self.assertEqual(ngi_hits[0]["severity"], "warn")

    def test_pulse_breaker_archetype_classification_and_filter(self) -> None:
        from backend.stats import classify_archetype

        # High-PA Pulse Gun + melee blade is still pulse_breaker; non-PA shotgun + blade is melee_rush
        base = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightArm": "HI-16: GU-Q1", "leftArm": "Vvc-770LB",
            "rightBack": "SG-026 HALDEMAN", "leftBack": "SG-026 HALDEMAN",
            "legs": "LG-011 MELANDER",
        }
        self.assertEqual(classify_archetype(compute_ac_stats(base)), "pulse_breaker")
        self.assertEqual(
            classify_archetype(compute_ac_stats({**base, "rightArm": "HG-003 COQUILLETT"})),
            "melee_rush",
        )

        # Explicit archetype filter only returns builds whose canonical archetype matches
        for arch in ("pulse_breaker", "tank_juggernaut", "missile_kite"):
            res = optimize_builds(None, preset_id="pve_auto", archetype=arch, top_k=5)
            self.assertIsNone(res["error"])
            self.assertTrue(res["builds"])
            self.assertTrue(all(b["archetype"] == arch for b in res["builds"]), f"{arch}: {[b['archetype'] for b in res['builds']]}")

        # Chapter 1 inventory lacks any Pulse Gun/Cannon -> honest empty error instead of melee_rush builds
        ch1_pb = optimize_builds(DEMO_PRESETS["chapter1"]["owned"], preset_id="pve_shield", archetype="pulse_breaker", top_k=5)
        self.assertEqual(ch1_pb["builds"], [])
        self.assertIn("Pulse Shield Breaker", ch1_pb["error"] or "")

        # Weapon Bay on a small inventory: filtering must still find mid_kinetic / missile_kite builds
        # (beam used to fill with off-archetype combos that were then dropped, leaving an empty result)
        for arch in ("mid_kinetic", "missile_kite"):
            bay = optimize_builds(
                DEMO_PRESETS["chapter1"]["owned"], preset_id="pve_boss", archetype=arch,
                os_tuning={"weapon_bay": True}, top_k=3,
            )
            self.assertIsNone(bay["error"], arch)
            self.assertTrue(all(b["archetype"] == arch for b in bay["builds"]), arch)

        # Shield mission: >=450 PA Pulse guns and blades used to hijack every loadout, flipping builds to
        # pulse_breaker / melee_rush so tetra_artillery and missile_kite came back empty
        for bay_on in (True, False):
            for arch in ("tetra_artillery", "missile_kite", "mid_kinetic"):
                sh = optimize_builds(
                    DEMO_PRESETS["midgame"]["owned"], preset_id="pve_shield", mission_id="ch1_attack_the_watchpoint",
                    archetype=arch, os_tuning={"weapon_bay": bay_on}, top_k=3,
                )
                self.assertIsNone(sh["error"], f"{arch} bay={bay_on}")
                self.assertTrue(all(b["archetype"] == arch for b in sh["builds"]), f"{arch} bay={bay_on}")

        # Serialized catalog exposes melee descriptions for build card labels
        units = {u["name"]: u for u in CATALOG.serialize_catalog()["Unit"]}
        self.assertTrue(units["Vvc-770LB"]["isMelee"])
        self.assertEqual(units["Vvc-770LB"]["desc"], "Laser Blade")
        self.assertTrue(units["HI-32: BU-TT/A"]["isMelee"])
        self.assertEqual(units["HI-32: BU-TT/A"]["desc"], "Pulse Blade")

    def test_balteus_tetrapod_melee_dual_pulse_and_weapon_bay_tip(self) -> None:
        from backend.scoring import _resolve_mission_context, score_build

        eff_preset, weights, mission = _resolve_mission_context("pve_shield", None, "ch1_attack_the_watchpoint", True)
        base_biped = {
            "rightArm": "HI-16: GU-Q1", "leftArm": "Vvc-770LB",
            "rightBack": "SG-026 HALDEMAN", "leftBack": "SG-026 HALDEMAN",
            "head": "HD-011 MELANDER", "core": "BD-011 MELANDER",
            "arms": "VP-46S", "legs": "LG-011 MELANDER",
            "booster": "ALULA/21E", "fcs": "FC-006 ABBOT",
            "generator": "VP-20D", "expansion": "ASSAULT ARMOR",
        }
        tetra = {**base_biped, "legs": "VP-424", "core": "DF-BD-08 TIAN-QIANG", "booster": "BST-G2/P04"}
        st_b = compute_ac_stats(base_biped)
        st_t = compute_ac_stats(tetra)
        self.assertGreater(
            score_build(st_b, weights, eff_preset, "pulse_breaker", mission=mission, use_mission_preset=True),
            score_build(st_t, weights, eff_preset, "pulse_breaker", mission=mission, use_mission_preset=True),
        )

        # Dual high-PA weapon (paWeaponCount == 2) beats single high-PA on Balteus with identical other stats
        st_1pa = {**st_b, "paWeaponCount": 1}
        st_2pa = {**st_b, "paWeaponCount": 2}
        self.assertGreater(
            score_build(st_2pa, weights, eff_preset, "pulse_breaker", mission=mission, use_mission_preset=True),
            score_build(st_1pa, weights, eff_preset, "pulse_breaker", mission=mission, use_mission_preset=True),
        )

        # Weapon Bay tip flags hanger arm weapons sharing trigger time on back slots
        tips = " ".join(i["text"] for i in analyze_build(base_biped, st_b, mission=mission)["issues"])
        self.assertIn("Weapon Bay (2 sides)", tips)


class TestArenaCatalog(unittest.TestCase):
    def test_arena_catalog_schema_and_coverage(self) -> None:
        from backend.arena import (
            ARENA_CATALOG,
            ARENA_LIST,
            get_arena,
            summarize_arena,
            validate_arena_catalog,
        )

        self.assertEqual(validate_arena_catalog(), [])
        self.assertEqual(len(ARENA_LIST), 41)
        self.assertEqual(sum(1 for a in ARENA_LIST if a["category"] == "records"), 29)
        self.assertEqual(sum(1 for a in ARENA_LIST if a["category"] == "analysis"), 12)
        self.assertEqual(get_arena("arena_100")["arena_id"], 100)
        self.assertEqual(get_arena("arena_128")["rank_label"], "01/S")
        self.assertIsNone(get_arena("missing"))
        for a in ARENA_LIST:
            st = a["enemy_stats"]
            self.assertGreater(st["ap"], 0, a["id"])
            self.assertGreater(st["effectiveAPKinetic"], 0, a["id"])
            self.assertGreater(st["effectiveAPEnergy"], 0, a["id"])
            self.assertGreater(st["effectiveAPExplosive"], 0, a["id"])
            self.assertIn(a["loadout_source"], {"param", "curated"})
            s = summarize_arena(a)
            self.assertIn("enemy_loadout", s)
            self.assertIn("enemy_stats", s)
            self.assertIn("weakestDefense", s["enemy_stats"])
        self.assertIn("arena_100", ARENA_CATALOG)

        # Reviewer fixes: all 41 loadouts unique (no 203/206 duplicate), Tank never flagged is_aerial,
        # and shield_break_bonus stays modest (< 0.12 so non-PA punish builds remain viable)
        sigs = {tuple(sorted(a["enemy_loadout"].items())) for a in ARENA_LIST}
        self.assertEqual(len(sigs), 41)
        self.assertNotIn("is_aerial", get_arena("arena_108")["threat_flags"])
        for a in ARENA_LIST:
            if "has_shield" in a["threat_flags"]:
                self.assertLess(a["score_profile"]["shield_break_bonus"], 0.12, a["id"])
        # Curated Hawkins (109) and MIND BETA (203) must be legal under patch 1.09 player limits
        for aid in ("arena_109", "arena_203"):
            st_chk = compute_ac_stats(get_arena(aid)["enemy_loadout"])
            self.assertTrue(st_chk["valid"], f"{aid} should be legal: {st_chk}")
        # is_energy_heavy must count all Energy weapons (e.g. Echo 211 / Institute 207)
        self.assertIn("is_energy_heavy", get_arena("arena_207")["threat_flags"])


class TestArenaSaveProgress(unittest.TestCase):
    def test_parse_arena_section_valid(self) -> None:
        from backend.save_parser import parse_arena_section

        sl2 = TestMissionProgressParser._build_synth_sl2(
            TestMissionProgressParser._sec("NpcArena", struct.pack("<5I", 4, 100, 101, 102, 103))
        )
        from backend.save_parser import _extract_user_data0
        pt, ok = _extract_user_data0(sl2)
        self.assertTrue(ok)
        self.assertEqual(parse_arena_section(pt), [100, 101, 102, 103])

    def test_parse_arena_section_empty_and_missing(self) -> None:
        from backend.save_parser import _extract_user_data0, parse_arena_section

        pt_missing, _ = _extract_user_data0(TestMissionProgressParser._build_synth_sl2(b""))
        self.assertEqual(parse_arena_section(pt_missing), [])

        pt_empty, _ = _extract_user_data0(
            TestMissionProgressParser._build_synth_sl2(
                TestMissionProgressParser._sec("NpcArena", struct.pack("<I", 0))
            )
        )
        self.assertEqual(parse_arena_section(pt_empty), [])

    def test_parse_arena_section_truncated_and_corrupted(self) -> None:
        from backend.save_parser import _extract_user_data0, parse_arena_section

        for bad in (b"\x01\x02", struct.pack("<I", 9999), struct.pack("<3I", 5, 100, 101)):
            pt, _ = _extract_user_data0(
                TestMissionProgressParser._build_synth_sl2(
                    TestMissionProgressParser._sec("NpcArena", bad)
                )
            )
            res = parse_arena_section(pt)
            if bad == struct.pack("<3I", 5, 100, 101):
                self.assertEqual(res, [100, 101])
            else:
                self.assertEqual(res, [])

    def test_infer_arena_progress_partial_all_cleared_and_demo(self) -> None:
        from backend.save_parser import infer_arena_progress

        p = infer_arena_progress([100, 101, 102, 103])
        self.assertEqual(p["detection_mode"], "save_flags")
        self.assertEqual(p["records_cleared"], 4)
        self.assertEqual(p["analysis_cleared"], 0)
        self.assertFalse(p["all_cleared"])
        self.assertEqual(p["recommended_arena_id"], "arena_104")
        self.assertGreaterEqual(len(p["candidate_arena_ids"]), 2)

        all_ids = list(range(100, 129)) + list(range(200, 212))
        p_all = infer_arena_progress(all_ids)
        self.assertEqual(p_all["records_cleared"], 29)
        self.assertEqual(p_all["analysis_cleared"], 12)
        self.assertTrue(p_all["all_cleared"])
        self.assertEqual(p_all["recommended_arena_id"], "arena_211")

        p_demo = infer_arena_progress([], is_demo=True)
        self.assertEqual(p_demo["detection_mode"], "demo")
        self.assertEqual(p_demo["records_cleared"], 0)
        self.assertEqual(p_demo["recommended_arena_id"], "arena_100")

        # 40/41 cleared still backfills 4 candidate pills cleanly
        p_40 = infer_arena_progress(all_ids[:-1])
        self.assertEqual(p_40["recommended_arena_id"], "arena_211")
        self.assertEqual(len(p_40["candidate_arena_ids"]), 4)


class TestArenaScoring(unittest.TestCase):
    def test_weapon_damage_ratios(self) -> None:
        ke_build = {
            "rightArm": "RF-024 TURNER",
            "leftArm": "DF-BA-06 XUAN-GE",
            "rightBack": None,
            "leftBack": None,
            "head": "HD-011 MELANDER",
            "core": "BD-011 MELANDER",
            "arms": "AR-011 MELANDER",
            "legs": "LG-011 MELANDER",
            "booster": "BST-G2/P04",
            "fcs": "FC-006 ABBOT",
            "generator": "VP-20C",
            "expansion": "PULSE ARMOR",
        }
        st_ke = compute_ac_stats(ke_build)
        self.assertGreater(st_ke["kineticWeaponRatio"], 0.0)
        self.assertGreater(st_ke["explosiveWeaponRatio"], 0.0)
        self.assertEqual(st_ke["enWeaponRatio"], 0.0)
        self.assertLessEqual(
            st_ke["kineticWeaponRatio"] + st_ke["explosiveWeaponRatio"] + st_ke["enWeaponRatio"],
            1.01,
        )

        en_build = {**ke_build, "rightArm": "VP-66LR", "leftArm": "VP-66LR", "generator": "VE-20A"}
        st_en = compute_ac_stats(en_build)
        self.assertGreater(st_en["enWeaponRatio"], 0.9)
        self.assertEqual(st_en["kineticWeaponRatio"], 0.0)
        self.assertEqual(st_en["explosiveWeaponRatio"], 0.0)

        # Energy melee/missile/drone weapons count in energyWeaponRatio even when not ENFirearmSpec-scaling
        en_melee = {**ke_build, "rightArm": None, "leftArm": "Vvc-770LB", "rightBack": "Vvc-703PM", "leftBack": None}
        st_em = compute_ac_stats(en_melee)
        self.assertGreater(st_em["energyWeaponRatio"], 0.9)
        self.assertEqual(st_em["enWeaponRatio"], 0.0)

    def test_arena_skips_long_mission_ammo_and_aoe_penalties(self) -> None:
        from backend.arena import get_arena
        from backend.missions import get_mission
        from backend.scoring import score_build

        base_stats = compute_ac_stats({
            "rightArm": "RF-024 TURNER",
            "leftArm": "MA-J-200 RANSETSU-RF",
            "rightBack": "BML-G1/P20MLT-04",
            "leftBack": "BML-G1/P20MLT-04",
            "head": "HD-011 MELANDER",
            "core": "BD-011 MELANDER",
            "arms": "AR-011 MELANDER",
            "legs": "LG-011 MELANDER",
            "booster": "BST-G2/P04",
            "fcs": "FC-006 ABBOT",
            "generator": "VP-20C",
            "expansion": "PULSE ARMOR",
        })
        st_low = {**base_stats, "lowAmmoCount": 2, "aoeWeaponCount": 0}
        st_ok = {**base_stats, "lowAmmoCount": 0, "aoeWeaponCount": 0}
        weights = {"ap": 55, "speed": 75, "stagger": 90, "damage": 90, "en": 70, "stability": 60}

        arena = get_arena("arena_100")
        long_m = get_mission("ch3_destroy_the_ice_worm") or get_mission("ch4_intercept_the_redguns")
        # Ensure we test against an ammo_importance=high mission
        from backend.missions import MISSIONS_LIST
        long_m = next(m for m in MISSIONS_LIST if m["score_profile"].get("ammo_importance") == "high")

        self.assertEqual(
            score_build(st_low, weights, "pve_boss", mission=arena, use_mission_preset=True),
            score_build(st_ok, weights, "pve_boss", mission=arena, use_mission_preset=True),
        )
        self.assertLess(
            score_build(st_low, weights, "pve_mission", mission=long_m, use_mission_preset=True),
            score_build(st_ok, weights, "pve_mission", mission=long_m, use_mission_preset=True),
        )

    def test_arena_shield_opponent_boosts_pa_weapons(self) -> None:
        from backend.arena import get_arena
        from backend.scoring import score_build

        weights = {"ap": 55, "speed": 75, "stagger": 88, "damage": 90, "en": 72, "stability": 60}
        st_base = compute_ac_stats({
            "rightArm": "RF-024 TURNER",
            "leftArm": "HI-32: BU-TT/A",
            "rightBack": "BML-G1/P20MLT-04",
            "leftBack": "BML-G1/P20MLT-04",
            "head": "HD-011 MELANDER",
            "core": "BD-011 MELANDER",
            "arms": "AR-011 MELANDER",
            "legs": "LG-011 MELANDER",
            "booster": "BST-G2/P04",
            "fcs": "FC-006 ABBOT",
            "generator": "VP-20C",
            "expansion": "ASSAULT ARMOR",
        })
        st_pa = {**st_base, "maxPAInterference": 500.0, "paWeaponCount": 1}
        st_nopa = {**st_base, "maxPAInterference": 100.0, "paWeaponCount": 0}
        shield_arena = get_arena("arena_104")  # Maeterlinck carries VP-61PS shield
        noshield_arena = get_arena("arena_100")  # Rummy has no shield/expansion

        d_shield = score_build(st_pa, weights, "pve_shield", mission=shield_arena, use_mission_preset=True) - score_build(st_nopa, weights, "pve_shield", mission=shield_arena, use_mission_preset=True)
        d_noshield = score_build(st_pa, weights, "pve_boss", mission=noshield_arena, use_mission_preset=True) - score_build(st_nopa, weights, "pve_boss", mission=noshield_arena, use_mission_preset=True)
        self.assertGreater(d_shield, d_noshield)

    def test_arena_defense_weakness_favors_weak_damage_type(self) -> None:
        from backend.scoring import score_build

        weights = {"ap": 55, "speed": 75, "stagger": 88, "damage": 90, "en": 72, "stability": 60}
        st_base = compute_ac_stats({
            "rightArm": "RF-024 TURNER",
            "leftArm": "RF-024 TURNER",
            "rightBack": None,
            "leftBack": None,
            "head": "HD-011 MELANDER",
            "core": "BD-011 MELANDER",
            "arms": "AR-011 MELANDER",
            "legs": "LG-011 MELANDER",
            "booster": "BST-G2/P04",
            "fcs": "FC-006 ABBOT",
            "generator": "VP-20C",
            "expansion": "PULSE ARMOR",
        })
        st_kin = {**st_base, "kineticWeaponRatio": 1.0, "enWeaponRatio": 0.0, "energyWeaponRatio": 0.0, "explosiveWeaponRatio": 0.0}
        st_en = {**st_base, "kineticWeaponRatio": 0.0, "enWeaponRatio": 1.0, "energyWeaponRatio": 1.0, "explosiveWeaponRatio": 0.0}

        weak_kin = {
            "id": "synth_k", "is_arena": True, "length": "duel", "threat_flags": [],
            "score_profile": {
                "ammo_importance": "none", "aoe_bonus": 0.0, "shield_break_bonus": 0.0,
                "defense_bias": {"kinetic": 0.34, "energy": 0.33, "explosive": 0.33},
                "enemy_defense_weakness": {"kinetic": 0.2, "energy": -0.2, "explosive": 0.0},
            },
        }
        weak_en = {
            **weak_kin,
            "id": "synth_e",
            "score_profile": {
                **weak_kin["score_profile"],
                "enemy_defense_weakness": {"kinetic": -0.2, "energy": 0.2, "explosive": 0.0},
            },
        }
        self.assertGreater(
            score_build(st_kin, weights, "pve_boss", mission=weak_kin, use_mission_preset=True),
            score_build(st_en, weights, "pve_boss", mission=weak_kin, use_mission_preset=True),
        )
        self.assertGreater(
            score_build(st_en, weights, "pve_boss", mission=weak_en, use_mission_preset=True),
            score_build(st_kin, weights, "pve_boss", mission=weak_en, use_mission_preset=True),
        )

    def test_arena_coral_bypasses_high_enemy_defense(self) -> None:
        from backend.arena import get_arena
        from backend.scoring import _unit_quick_score, score_build

        weights = {"ap": 55, "speed": 75, "stagger": 88, "damage": 90, "en": 72, "stability": 60}
        st_coral = compute_ac_stats({
            "rightArm": "IA-C01W6: NB-REDSHIFT",
            "leftArm": None,
            "rightBack": None,
            "leftBack": None,
            "head": "HD-011 MELANDER",
            "core": "BD-011 MELANDER",
            "arms": "AR-011 MELANDER",
            "legs": "LG-011 MELANDER",
            "booster": "BST-G2/P04",
            "fcs": "FC-006 ABBOT",
            "generator": "VP-20C",
            "expansion": "PULSE ARMOR",
        })
        self.assertEqual(st_coral["coralWeaponRatio"], 1.0)
        self.assertEqual(st_coral["energyWeaponRatio"], 0.0)
        self.assertEqual(st_coral["kineticWeaponRatio"], 0.0)
        self.assertEqual(st_coral["explosiveWeaponRatio"], 0.0)

        st_nocoral = {**st_coral, "coralWeaponRatio": 0.0}
        tank_arena = get_arena("arena_123")  # V.II Snail (high defense: ap=13940, avg eAP=20224)
        light_arena = get_arena("arena_120")  # V.IV Rusty (low defense: ap=8540, avg eAP=8648)
        self.assertIsNotNone(tank_arena)
        self.assertIsNotNone(light_arena)

        delta_tank = (
            score_build(st_coral, weights, "pve_boss", mission=tank_arena, use_mission_preset=True)
            - score_build(st_nocoral, weights, "pve_boss", mission=tank_arena, use_mission_preset=True)
        )
        delta_light = (
            score_build(st_coral, weights, "pve_boss", mission=light_arena, use_mission_preset=True)
            - score_build(st_nocoral, weights, "pve_boss", mission=light_arena, use_mission_preset=True)
        )
        self.assertGreater(delta_tank, 3.0)
        self.assertGreater(delta_tank, delta_light + 2.5)

        # Quick score also credits Coral defense-bypass against high-def Arena AC
        qs_tank = _unit_quick_score("IA-C01W6: NB-REDSHIFT", weights, "pve_boss", mission=tank_arena, use_mission_preset=True)
        qs_light = _unit_quick_score("IA-C01W6: NB-REDSHIFT", weights, "pve_boss", mission=light_arena, use_mission_preset=True)
        self.assertGreater(qs_tank, qs_light + 20.0)

        # Missing enemy_stats falls back safely to 0 bonus
        synth = {
            "id": "synth_no_es", "is_arena": True, "length": "duel", "threat_flags": [],
            "score_profile": {"ammo_importance": "none", "aoe_bonus": 0.0, "shield_break_bonus": 0.0},
        }
        self.assertEqual(
            score_build(st_coral, weights, "pve_boss", mission=synth, use_mission_preset=True),
            score_build(st_nocoral, weights, "pve_boss", mission=synth, use_mission_preset=True),
        )

    def test_score_build_breakdown_matches_score_build_and_baseline(self) -> None:
        from backend.missions import get_mission
        from backend.scoring import score_build, score_build_breakdown

        weights = {"ap": 55, "speed": 75, "stagger": 88, "damage": 90, "en": 72, "stability": 60}
        valid_build = {
            "rightArm": "RF-024 TURNER",
            "leftArm": "HI-32: BU-TT/A",
            "rightBack": "BML-G1/P20MLT-04",
            "leftBack": "BML-G1/P20MLT-04",
            "head": "HD-011 MELANDER",
            "core": "BD-011 MELANDER",
            "arms": "AR-011 MELANDER",
            "legs": "LG-011 MELANDER",
            "booster": "BST-G2/P04",
            "fcs": "FC-008 TALBOT",
            "generator": "VP-20C",
            "expansion": "PULSE ARMOR",
        }
        st_valid = compute_ac_stats(valid_build)
        bd = score_build_breakdown(st_valid, weights, "pve_boss")
        sc = score_build(st_valid, weights, "pve_boss")
        self.assertIsNotNone(bd)
        expected_keys = (
            "ap", "stability", "speed", "en", "stagger", "damage",
            "weights", "weighted_raw", "adjustments", "empty_penalty",
            "required_bonus", "total",
        )
        for key in expected_keys:
            self.assertIn(key, bd)
        self.assertEqual(bd["total"], sc)

        # Invalid stats return None
        self.assertIsNone(score_build_breakdown({**st_valid, "valid": False}, weights, "pve_boss"))

        # Infinite EN mission zeroes effective EN weight
        inf_m = get_mission("ch1_destroy_the_weaponized_mining_ship")
        inf_mission = {**(inf_m or {"id": "inf", "score_profile": {}}), "infinite_en": True}
        bd_inf = score_build_breakdown(st_valid, weights, "pve_boss", mission=inf_mission, use_mission_preset=True)
        self.assertEqual(bd_inf["weights"]["en"], 0.0)

        # Valid baseline in optimize_builds carries matching score_breakdown
        res_ok = optimize_builds(owned=None, preset_id="pve_auto", current_build=valid_build, top_k=2)
        self.assertIsNotNone(res_ok["baseline"]["score"])
        self.assertEqual(res_ok["baseline"]["score_breakdown"]["total"], res_ok["baseline"]["score"])

        # Overburdened baseline sets score and score_breakdown to None
        heavy_build = {
            **valid_build,
            "rightArm": "44-142 KRSV",
            "leftArm": "44-142 KRSV",
            "rightBack": "VE-60LCA",
            "leftBack": "VE-60LCA",
            "legs": "EL-TL-10 FIRMEZA",
            "generator": "AG-J-098 JOSO",
        }
        res_bad = optimize_builds(owned=None, preset_id="pve_auto", current_build=heavy_build, top_k=2)
        self.assertIsNotNone(res_bad["baseline"])
        self.assertIsNone(res_bad["baseline"]["score"])
        self.assertIsNone(res_bad["baseline"]["score_breakdown"])

        # Required mission weapon adds required_bonus into both score and breakdown.total
        req_m = get_mission("ch3_destroy_the_ice_worm")
        req_name = req_m["required_weapons"][0]
        req_build = {**valid_build, "rightBack": req_name, "generator": "IB-C03G: NGI 000", "legs": "LG-022T BORNEMISSZA", "booster": "(NOTHING)"}
        res_req = optimize_builds(owned=None, preset_id="pve_auto", current_build=req_build, mission_id=req_m["id"], top_k=2)
        req_bd = res_req["baseline"]["score_breakdown"]
        self.assertGreater(req_bd["required_bonus"], 0.0)
        self.assertEqual(req_bd["total"], res_req["baseline"]["score"])

    def test_eule_60d_not_counted_as_shield_breaker(self) -> None:
        from backend.missions import get_mission
        from backend.scoring import _pa_quick_bonus

        eule = CATALOG.get("Unit", "EULE/60D")
        m11 = get_mission("ch1_attack_the_watchpoint")
        self.assertEqual(_pa_quick_bonus(eule, "pve_shield", m11, True), 0.0)
        self.assertEqual(_pa_quick_bonus(eule, "pve_shield", None, False), 0.0)

        st_eule = compute_ac_stats({
            "rightArm": "RF-024 TURNER",
            "leftArm": None,
            "rightBack": None,
            "leftBack": "EULE/60D",
            "head": "HD-011 MELANDER",
            "core": "BD-011 MELANDER",
            "arms": "AR-011 MELANDER",
            "legs": "LG-011 MELANDER",
            "booster": "BST-G2/P04",
            "fcs": "FC-006 ABBOT",
            "generator": "VP-20C",
            "expansion": "ASSAULT ARMOR",
        })
        self.assertEqual(st_eule["maxPAInterference"], 0.0)
        self.assertEqual(st_eule["paWeaponCount"], 0)

        res = optimize_builds(owned=None, preset_id="pve_auto", mission_id="ch1_attack_the_watchpoint", use_mission_preset=True, top_k=3)
        self.assertNotIn("EULE/60D", res["builds"][0]["build"].values())

    def test_aerial_intercept_missions_avoid_heavy_bricks_and_melee(self) -> None:
        # High-speed / intercept / floating-city missions must not recommend 100k+ VERRILL bricks
        for mid in (
            "ch3_coral_export_denial",
            "ch3_survey_the_uninhabited_floating_city",
            "ch3_heavy_missile_launch_support",
            "ch5_take_the_uninhabited_floating_city",
            "ch4_underground_exploration_depth_1",
        ):
            res = optimize_builds(owned=None, preset_id="pve_auto", mission_id=mid, use_mission_preset=True, top_k=3)
            top = res["builds"][0]
            st = top["stats"]
            self.assertLessEqual(st["totalWeight"], 85000, f"{mid}: {top['archetype']} wt={st['totalWeight']}")
            self.assertGreaterEqual(st.get("abSpeed", 0), 420, f"{mid}: {top['archetype']} ab={st.get('abSpeed')}")
            self.assertNotEqual(top["archetype"], "melee_rush", f"{mid}: got melee_rush")

        # M29 specifically must favor missile_kite or mid_kinetic over energy_spec / melee_rush
        m29 = optimize_builds(owned=None, preset_id="pve_auto", mission_id="ch3_coral_export_denial", use_mission_preset=True, top_k=3)
        self.assertIn(m29["builds"][0]["archetype"], ("missile_kite", "mid_kinetic"))

        # M26 (shielded AC duel) must not pick a 100k+ PA=0 brick
        m26 = optimize_builds(owned=None, preset_id="pve_auto", mission_id="ch3_eliminate_honest_brute", use_mission_preset=True, top_k=3)
        m26_top = m26["builds"][0]
        self.assertTrue(
            m26_top["stats"]["totalWeight"] <= 85000 or m26_top["stats"]["maxPAInterference"] >= 200.0,
            f"M26 got {m26_top['archetype']} wt={m26_top['stats']['totalWeight']} pa={m26_top['stats']['maxPAInterference']}",
        )

    def test_mid_kinetic_hard_stance_ordering_and_aerial_multilock(self) -> None:
        from backend.missions import get_mission
        from backend.scoring import _unit_quick_score

        m29 = get_mission("ch3_coral_export_denial")
        w = m29["weights"]
        # Hard-stance IRIDIUM must take the +22 branch instead of stealing the +55 mobile-rifle bonus
        qs_irid = _unit_quick_score("IRIDIUM", w, "pve_mission", "mid_kinetic", mission=m29, use_mission_preset=True)
        qs_irid_no_arch = _unit_quick_score("IRIDIUM", w, "pve_mission", None, mission=m29, use_mission_preset=True)
        self.assertAlmostEqual(qs_irid - qs_irid_no_arch, 22.0, delta=0.5)

        # Multi-lock missile P05MLT-10 earns aerial aoe_clear credit on M29
        qs_mlt_m29 = _unit_quick_score("BML-G2/P05MLT-10", w, "pve_mission", "missile_kite", mission=m29, use_mission_preset=True)
        qs_mlt_plain = _unit_quick_score("BML-G2/P05MLT-10", w, "pve_mission", "missile_kite", mission=None, use_mission_preset=False)
        self.assertGreater(qs_mlt_m29, qs_mlt_plain + 25.0)

        # M29 #1 must be fast (wt <= 85k) and lead with mobile mid-range or homing weapons
        m29_res = optimize_builds(owned=None, preset_id="pve_auto", mission_id="ch3_coral_export_denial", use_mission_preset=True, top_k=3)
        top = m29_res["builds"][0]
        self.assertIn(top["archetype"], ("mid_kinetic", "missile_kite"))
        self.assertLessEqual(top["stats"]["totalWeight"], 85000)

    def test_resolve_mission_context_rejects_both_ids(self) -> None:
        from backend.scoring import _resolve_mission_context

        with self.assertRaises(ValueError):
            _resolve_mission_context("pve_auto", None, "ch1_illegal_entry", True, arena_id="arena_100")

    def test_arena_manual_preset_avoids_double_stacking(self) -> None:
        from backend.scoring import score_build

        weights = {"ap": 55, "speed": 75, "stagger": 88, "damage": 90, "en": 72, "stability": 60}
        st_base = compute_ac_stats({
            "rightArm": "RF-024 TURNER",
            "leftArm": "RF-024 TURNER",
            "rightBack": None,
            "leftBack": None,
            "head": "HD-011 MELANDER",
            "core": "BD-011 MELANDER",
            "arms": "AR-011 MELANDER",
            "legs": "LG-011 MELANDER",
            "booster": "BST-G2/P04",
            "fcs": "FC-006 ABBOT",
            "generator": "VP-20C",
            "expansion": "ASSAULT ARMOR",
        })
        st_pa = {**st_base, "maxPAInterference": 500.0, "paWeaponCount": 1}
        arena_sh = {
            "id": "synth_sh", "is_arena": True, "length": "duel", "threat_flags": ["has_shield"],
            "score_profile": {
                "ammo_importance": "none", "aoe_bonus": 0.0, "shield_break_bonus": 0.14,
                "defense_bias": {},
                "enemy_defense_weakness": {"kinetic": 0.2, "energy": -0.2, "explosive": 0.0},
            },
        }
        # Manual preset (use_mission_preset=False) gives same score as no-mission with same defense_bias
        self.assertAlmostEqual(
            score_build(st_pa, weights, "pve_shield", mission=arena_sh, use_mission_preset=False),
            score_build(st_pa, weights, "pve_shield", mission=None, use_mission_preset=False),
            places=5,
        )


class TestWeaponBayPenalty(unittest.TestCase):
    def test_simulate_weapon_bay_pair_duty_cycles(self) -> None:
        from backend.stats import CATALOG, simulate_weapon_bay_pair

        r_r = simulate_weapon_bay_pair(CATALOG.get("Unit", "MA-J-200 RANSETSU-RF"), CATALOG.get("Unit", "MA-J-200 RANSETSU-RF"), 0.60)
        self.assertLess((r_r["u_arm"] + r_r["u_back"]) / 2.0, 0.65)
        self.assertGreaterEqual(r_r["u_arm"], 0.20)
        self.assertLessEqual(r_r["u_arm"], 1.0)

        c_h = simulate_weapon_bay_pair(CATALOG.get("Unit", "HG-003 COQUILLETT"), CATALOG.get("Unit", "SG-026 HALDEMAN"), 0.60)
        self.assertLess((c_h["u_arm"] + c_h["u_back"]) / 2.0, 0.80)

        g_g = simulate_weapon_bay_pair(CATALOG.get("Unit", "HI-16: GU-Q1"), CATALOG.get("Unit", "HI-16: GU-Q1"), 0.60)
        self.assertGreater((g_g["u_arm"] + g_g["u_back"]) / 2.0, 0.95)
        self.assertTrue(g_g["has_overheat_gun"])

        h_pro = simulate_weapon_bay_pair(CATALOG.get("Unit", "SG-026 HALDEMAN"), CATALOG.get("Unit", "SG-026 HALDEMAN"), 0.40)
        h_avg = simulate_weapon_bay_pair(CATALOG.get("Unit", "SG-026 HALDEMAN"), CATALOG.get("Unit", "SG-026 HALDEMAN"), 0.60)
        h_cas = simulate_weapon_bay_pair(CATALOG.get("Unit", "SG-026 HALDEMAN"), CATALOG.get("Unit", "SG-026 HALDEMAN"), 0.90)
        self.assertGreaterEqual(h_pro["u_arm"] + h_pro["u_back"], h_avg["u_arm"] + h_avg["u_back"])
        self.assertGreater(h_avg["u_arm"] + h_avg["u_back"], h_cas["u_arm"] + h_cas["u_back"])

    def test_compute_ac_stats_scales_bay_and_tip_shows_metrics(self) -> None:
        base_frame = {
            "head": "HD-011 MELANDER", "core": "BD-011 MELANDER", "arms": "AR-011 MELANDER", "legs": "LG-011 MELANDER",
            "booster": "BST-G2/P04", "fcs": "FC-006 ABBOT", "generator": "VP-20C", "expansion": "PULSE ARMOR",
        }
        bay_build = {
            **base_frame,
            "rightArm": "MA-J-200 RANSETSU-RF",
            "rightBack": "MA-J-200 RANSETSU-RF",
            "leftArm": None,
            "leftBack": None,
        }
        single_build = {**base_frame, "rightArm": "MA-J-200 RANSETSU-RF", "rightBack": None, "leftArm": None, "leftBack": None}
        st_bay = compute_ac_stats(bay_build, swap_style="balanced")
        st_one = compute_ac_stats(single_build, swap_style="balanced")
        self.assertEqual(st_bay["bayPairCount"], 1)
        self.assertLess(st_bay["dps"], st_one["dps"] * 1.45)
        self.assertEqual(len(st_bay["bayDetails"]), 1)
        tips = " ".join(i["text"] for i in analyze_build(bay_build, st_bay)["issues"])
        self.assertIn("sw/s", tips)
        self.assertIn("wait", tips)
        self.assertIn("%", tips)

    def test_score_build_penalizes_casual_more_than_pro(self) -> None:
        from backend.scoring import score_build

        bay2 = {
            "rightArm": "SG-026 HALDEMAN", "rightBack": "44-141 JVLN ALPHA",
            "leftArm": "HI-32: BU-TT/A", "leftBack": "HI-16: GU-Q1",
            "head": "HD-011 MELANDER", "core": "BD-011 MELANDER", "arms": "AR-011 MELANDER", "legs": "LG-011 MELANDER",
            "booster": "BST-G2/P04", "fcs": "FC-006 ABBOT", "generator": "VP-20D", "expansion": "PULSE ARMOR",
        }
        w = {"ap": 55, "speed": 75, "stagger": 90, "damage": 90, "en": 70, "stability": 60}
        sc_pro = score_build(compute_ac_stats(bay2, swap_style="pro"), w, "pve_boss")
        sc_bal = score_build(compute_ac_stats(bay2, swap_style="balanced"), w, "pve_boss")
        sc_cas = score_build(compute_ac_stats(bay2, swap_style="casual"), w, "pve_boss")
        self.assertGreater(sc_pro, sc_bal)
        self.assertGreater(sc_bal, sc_cas)

    def test_no_swap_mode_excludes_weapon_bay_even_when_unlocked(self) -> None:
        from backend.stats import CATALOG, DEFAULT_OS_TUNING

        demo = DEMO_PRESETS["midgame"]
        os_t = {**DEFAULT_OS_TUNING, "weapon_bay": True}
        res = optimize_builds(demo["owned"], preset_id="pve_boss", os_tuning=os_t, swap_style="no_swap", top_k=5)
        self.assertGreaterEqual(len(res["builds"]), 1)
        for b in res["builds"]:
            for s in ("rightBack", "leftBack"):
                p = b["build"].get(s)
                if p and p != "(NOTHING)":
                    u = CATALOG.get("Unit", p)
                    self.assertFalse(u.get("RightArm") or u.get("LeftArm"), f"no_swap put arm weapon {p} on {s}")

    def test_sim_bay_symmetry_and_latent_swap_guard(self) -> None:
        from backend.stats import CATALOG, _sim_bay_cached, simulate_weapon_bay_pair

        # Identical long-cycle weapons must report symmetric utilization (no horizon-cut asymmetry)
        rr = simulate_weapon_bay_pair(CATALOG.get("Unit", "MA-J-200 RANSETSU-RF"), CATALOG.get("Unit", "MA-J-200 RANSETSU-RF"), 0.60)
        self.assertEqual(rr["u_arm"], rr["u_back"])

        # When reload (0.5s) is shorter than t_swap (0.9s), never swap back and forth
        ua, ub, sws, _ = _sim_bay_cached(2.0, 0.5, 2.0, 0.5, 0.9)
        self.assertEqual(sws, 0.0)
        self.assertGreaterEqual(ua, 0.99)

    def test_weapon_bay_cycle_matches_derived_overheat_and_melee(self) -> None:
        from backend.stats import CATALOG, _weapon_bay_cycle

        nb = _weapon_bay_cycle(CATALOG.get("Unit", "IA-C01W6: NB-REDSHIFT"))
        self.assertIsNotNone(nb)
        # Passive cooling makes NB-REDSHIFT take 5 shots to overheat (4 intervals), not 4 shots (3 intervals)
        self.assertGreater(nb[0], 3.0)

        ld = _weapon_bay_cycle(CATALOG.get("Unit", "VP-67LD"))
        self.assertIsNotNone(ld)
        # VP-67LD has ConsecutiveHits=3 so total cycle > 3.5s (not 0.9 + 1.86 = 2.76s)
        self.assertGreater(ld[0] + ld[1], 3.5)

    def test_damage_ratios_reflect_bay_duty_cycle(self) -> None:
        frame = {
            "head": "HD-011 MELANDER", "core": "BD-011 MELANDER", "arms": "AR-011 MELANDER", "legs": "LG-011 MELANDER",
            "booster": "BST-G2/P04", "fcs": "FC-006 ABBOT", "generator": "VP-20C", "expansion": "PULSE ARMOR",
        }
        # Right side has low-duty RANSETSU-RF bay pair (Kinetic); left has full-uptime Energy rifle
        st_mixed = compute_ac_stats({
            **frame,
            "rightArm": "MA-J-200 RANSETSU-RF", "rightBack": "MA-J-200 RANSETSU-RF",
            "leftArm": "VP-66LR", "leftBack": None,
        }, swap_style="balanced")
        st_nobay = compute_ac_stats({
            **frame,
            "rightArm": "MA-J-200 RANSETSU-RF", "rightBack": None,
            "leftArm": "VP-66LR", "leftBack": None,
        }, swap_style="balanced")
        # Scaled 2x RANSETSU bay (~1.12x) vs 1x RANSETSU (1.0x) shifts Kinetic ratio slightly, far below unscaled 2.0x
        self.assertLess(st_mixed["kineticWeaponRatio"], 0.72)
        self.assertGreater(st_mixed["energyWeaponRatio"], 0.28)
        self.assertGreater(st_mixed["kineticWeaponRatio"], st_nobay["kineticWeaponRatio"])

    def test_upgrades_dream_build_respects_swap_style(self) -> None:
        from backend.stats import CATALOG, DEFAULT_OS_TUNING
        from backend.upgrades import compute_shop_upgrades

        os_on = {**DEFAULT_OS_TUNING, "weapon_bay": True}
        up_ns = compute_shop_upgrades(DEMO_PRESETS["midgame"]["owned"], preset_id="pve_boss", os_tuning=os_on, swap_style="no_swap")
        self.assertIsNotNone(up_ns["dream_build"])
        self.assertEqual(up_ns["dream_build"]["stats"]["swapStyle"], "no_swap")
        self.assertEqual(up_ns["dream_build"]["stats"]["bayPairCount"], 0)
        for s in ("rightBack", "leftBack"):
            p = up_ns["dream_build"]["build"].get(s)
            if p and p != "(NOTHING)":
                u = CATALOG.get("Unit", p)
                self.assertFalse(u.get("RightArm") or u.get("LeftArm"))

        up_cas = compute_shop_upgrades(DEMO_PRESETS["midgame"]["owned"], preset_id="pve_boss", os_tuning=os_on, swap_style="casual")
        self.assertEqual(up_cas["dream_build"]["stats"]["swapStyle"], "casual")

    def test_api_rejects_invalid_swap_style(self) -> None:
        from pydantic import ValidationError
        from backend.main import OptimizeRequest, UpgradesRequest

        with self.assertRaises(ValidationError):
            OptimizeRequest(swap_style="invalid_mode")
        with self.assertRaises(ValidationError):
            UpgradesRequest(owned={}, swap_style="invalid_mode")

    def test_no_swap_lock_error_and_bay_tip_label(self) -> None:
        from backend.stats import DEFAULT_OS_TUNING

        os_on = {**DEFAULT_OS_TUNING, "weapon_bay": True}
        res = optimize_builds(
            DEMO_PRESETS["full"]["owned"],
            preset_id="pve_boss",
            os_tuning=os_on,
            locked={"rightBack": "SG-027 ZIMMERMAN"},
            swap_style="no_swap",
            top_k=1,
        )
        self.assertEqual(res["builds"], [])
        self.assertIn("No Swap", res["error"])

        bay_build = {
            "rightArm": "SG-026 HALDEMAN", "rightBack": "44-141 JVLN ALPHA",
            "leftArm": None, "leftBack": None,
            "head": "HD-011 MELANDER", "core": "BD-011 MELANDER", "arms": "AR-011 MELANDER", "legs": "LG-011 MELANDER",
            "booster": "BST-G2/P04", "fcs": "FC-006 ABBOT", "generator": "VP-20C", "expansion": "PULSE ARMOR",
        }
        st_ns = compute_ac_stats(bay_build, swap_style="no_swap")
        tips = " ".join(i["text"] for i in analyze_build(bay_build, st_ns)["issues"])
        self.assertIn("est. 0.90s", tips)

        # bestChargeDirectDps reflects bay_mult u_dir on a charge gun in a Weapon Bay pair
        single_chg = {**bay_build, "rightArm": "VP-66LR", "rightBack": None}
        pair_chg = {**bay_build, "rightArm": "VP-66LR", "rightBack": "VP-66LR"}
        st_sc = compute_ac_stats(single_chg, swap_style="casual")
        st_pc = compute_ac_stats(pair_chg, swap_style="casual")
        self.assertLess(st_pc["bestChargeDirectDps"], st_sc["bestChargeDirectDps"])


class TestAuditLoopFixes(unittest.TestCase):
    def test_stats_fixes(self) -> None:
        from backend.stats import CATALOG, _sim_bay_cached, _weapon_bay_cycle, compute_ac_stats, normalize_os_tuning

        # Magazine burst weapon divides MagazineRounds by bullet_group in Weapon Bay cycle
        pfau = CATALOG.get("Unit", "PFAU/66D")
        t_act, _, _ = _weapon_bay_cycle(pfau)
        self.assertAlmostEqual(t_act, (6 / 3 - 1) / 2.4, places=3)
        turret = CATALOG.get("Unit", "VP-60LT")
        t_act_t, _, _ = _weapon_bay_cycle(turret)
        self.assertGreater(t_act_t, 0.25)

        # _sim_bay_cached uses max(t + t_swap, ready[other])
        self.assertEqual(_sim_bay_cached(0.25, 2.5, 0.25, 2.2, 0.6), (1.0, 0.891, 0.727, 0.382))

        # goodChargeCount reflects live EN Firearm Spec (no stale _has_good_charge)
        low_en_b = {
            **DEMO_PRESETS["chapter1"]["equipped"],
            "rightArm": "VP-66LR",
            "leftArm": None,
            "rightBack": None,
            "leftBack": None,
            "generator": "DF-GN-02 LING-TAI",
        }
        st_low = compute_ac_stats(low_en_b)
        self.assertTrue(st_low["valid"])
        self.assertEqual(st_low["goodChargeCount"], 0)

        # Invalid expansion raises ValueError
        with self.assertRaises(ValueError):
            compute_ac_stats({**DEMO_PRESETS["chapter1"]["equipped"], "expansion": "FAKE EXPANSION"})

        # String "false" for weapon_bay normalizes to False
        self.assertFalse(normalize_os_tuning({"weapon_bay": "false"})["weapon_bay"])
        self.assertTrue(normalize_os_tuning({"weapon_bay": "true"})["weapon_bay"])

    def test_scoring_fixes(self) -> None:
        from backend.missions import get_mission
        from backend.scoring import _explain_build, _resolve_mission_context, _unit_quick_score, score_build
        from backend.stats import compute_ac_stats

        # Mission enemy_en_resist uses energyWeaponRatio (includes melee/missiles with Energy damage)
        en_non_spec = {
            "rightArm": None,
            "leftArm": "HI-32: BU-TT/A",
            "rightBack": "Vvc-70VPM",
            "leftBack": "Vvc-703PM",
            "head": "HD-011 MELANDER",
            "core": "BD-011 MELANDER",
            "arms": "AR-011 MELANDER",
            "legs": "LG-011 MELANDER",
            "booster": "BST-G2/P04",
            "fcs": "FC-006 ABBOT",
            "generator": "VP-20C",
            "expansion": "PULSE ARMOR",
        }
        st_en = compute_ac_stats(en_non_spec)
        self.assertTrue(st_en["valid"])
        self.assertEqual(st_en["enWeaponRatio"], 0.0)
        self.assertEqual(st_en["energyWeaponRatio"], 1.0)
        m_res = get_mission("ch5_destroy_the_drive_block")
        m_neu = {**m_res, "score_profile": {**m_res["score_profile"], "enemy_en_resist": 0.0}}
        w = {"ap": 50, "speed": 50, "stagger": 50, "damage": 50, "en": 50, "stability": 50}
        sc_res = score_build(st_en, w, "pve_boss", mission=m_res, use_mission_preset=True)
        sc_neu = score_build(st_en, w, "pve_boss", mission=m_neu, use_mission_preset=True)
        self.assertLess(sc_res, sc_neu - 5.0)
        self.assertTrue(any("EN resistance" in r for r in _explain_build(en_non_spec, st_en, "pve_boss", mission=m_res)))
        self.assertLess(
            _unit_quick_score("VP-66LR", w, "pve_shield", "energy_spec", mission=m_res, use_mission_preset=True),
            _unit_quick_score("VP-66LR", w, "pve_shield", "energy_spec", mission=m_neu, use_mission_preset=True),
        )

        # hasBurn ignores mission shield_break_bonus when use_mission_preset=False
        burn_b = {**DEMO_PRESETS["midgame"]["equipped"], "rightArm": "WB-0000 BAD COOK"}
        st_burn = compute_ac_stats(burn_b)
        m_sh = get_mission("ch1_attack_the_watchpoint")
        m_nosh = {**m_sh, "score_profile": {**m_sh["score_profile"], "shield_break_bonus": 0.0}}
        self.assertEqual(
            score_build(st_burn, w, "pve_boss", mission=m_sh, use_mission_preset=False),
            score_build(st_burn, w, "pve_boss", mission=m_nosh, use_mission_preset=False),
        )

        # Tank + lunging melee does not print "Booster None"
        tank_melee = {
            **DEMO_PRESETS["midgame"]["equipped"],
            "legs": "LG-022T BORNEMISSZA",
            "arms": "AA-J-123 BASHO",
            "leftArm": "PB-033M ASHMEAD",
            "rightArm": "RF-024 TURNER",
            "booster": None,
        }
        st_tm = compute_ac_stats(tank_melee)
        reasons_tm = " ".join(_explain_build(tank_melee, st_tm, "pve_boss"))
        self.assertNotIn("Booster None", reasons_tm)

        # Invalid/NaN custom_weights preserve mission weight
        _, rw_nan, _ = _resolve_mission_context("pve_auto", {"stagger": float("nan")}, "ch1_attack_the_watchpoint", True)
        self.assertEqual(rw_nan["stagger"], 85.0)
        _, rw_bad, _ = _resolve_mission_context("pve_auto", {"stagger": "bad"}, "ch1_attack_the_watchpoint", True)
        self.assertEqual(rw_bad["stagger"], 85.0)

    def test_optimizer_and_upgrades_fixes(self) -> None:
        from backend.optimizer import _generate_weapon_loadouts, _select_diverse, optimize_builds
        from backend.stats import compute_ac_stats
        from backend.upgrades import compute_shop_upgrades

        # Frame optimizer respects archetype_filter so dual VE-66LRA finds legal mid_kinetic build
        r_mk = optimize_builds(
            owned=None,
            archetype="mid_kinetic",
            locked={"rightArm": "VE-66LRA", "leftArm": "VE-66LRA"},
            os_tuning={"weapon_bay": False},
        )
        self.assertIsNone(r_mk["error"])
        self.assertEqual(r_mk["builds"][0]["archetype"], "mid_kinetic")

        # Empty weapons build has non-empty archetype_label
        r_emp = optimize_builds(
            owned=DEMO_PRESETS["chapter1"]["owned"],
            excluded=[p for s in ("rightArm", "leftArm", "rightBack", "leftBack") for p in DEMO_PRESETS["chapter1"]["owned"][s]],
        )
        self.assertIsNone(r_emp["error"])
        self.assertEqual(r_emp["builds"][0]["archetype"], "empty")
        self.assertTrue(r_emp["builds"][0]["archetype_label"])

        # Locked fcs does not hide other owned FCS from analyze_build
        own_fcs = {
            **DEMO_PRESETS["chapter1"]["owned"],
            "rightArm": ["SG-027 ZIMMERMAN"],
            "leftArm": ["SG-027 ZIMMERMAN"],
            "fcs": ["FCS-G1/P01", "FC-006 ABBOT"],
        }
        r_fcs = optimize_builds(owned=own_fcs, locked={"fcs": "FCS-G1/P01"})
        issues_txt = " ".join(i["text"] for i in r_fcs["builds"][0]["analysis"]["issues"])
        self.assertIn("FC-006 ABBOT", issues_txt)

        # Pure L/R mirror loadouts deduplicate in _select_diverse
        base_f = {
            "head": "HD-011 MELANDER", "core": "BD-011 MELANDER", "arms": "AR-011 MELANDER", "legs": "LG-011 MELANDER",
            "booster": "BST-G2/P04", "fcs": "FC-006 ABBOT", "generator": "VP-20C", "expansion": "PULSE ARMOR",
        }
        b1 = {**base_f, "rightArm": "SG-027 ZIMMERMAN", "rightBack": "SONGBIRDS", "leftArm": "MA-E-210 ETSUJIN", "leftBack": "BML-G1/P20MLT-04"}
        b2 = {**base_f, "rightArm": "MA-E-210 ETSUJIN", "rightBack": "BML-G1/P20MLT-04", "leftArm": "SG-027 ZIMMERMAN", "leftBack": "SONGBIRDS"}
        sel = _select_diverse([(80.0, b1, compute_ac_stats(b1), "mid_kinetic"), (79.0, b2, compute_ac_stats(b2), "mid_kinetic")], top_k=5)
        self.assertEqual(len(sel), 1)

        # Both mission_id and arena_id returns error instead of raising
        r_both = optimize_builds(owned=DEMO_PRESETS["chapter1"]["owned"], mission_id="ch1_illegal_entry", arena_id="arena_100")
        self.assertIn("error", r_both)
        self.assertTrue(r_both["error"])

        # Unknown mission_id emits mission_warnings
        r_unk = optimize_builds(owned=DEMO_PRESETS["chapter1"]["owned"], mission_id="does_not_exist")
        self.assertTrue(r_unk["mission_warnings"])

        # Tank/booster lock conflict returns clear error
        r_tb = optimize_builds(
            owned=DEMO_PRESETS["midgame"]["owned"],
            locked={"booster": "(NOTHING)", "legs": "LG-011 MELANDER"},
        )
        self.assertIn("Tank", r_tb["error"])

        # breaks_identity exempts locked weapons by slot, not by name
        cands_pa = {
            "rightArm": ["HI-18: GU-A2"],
            "leftArm": ["HI-18: GU-A2", "VP-66LR"],
            "rightBack": ["VP-60LCS"],
            "leftBack": ["VP-60LCS"],
            "head": ["VP-44D"], "core": ["VP-40S"], "arms": ["VP-46D"], "legs": ["VP-422"],
            "booster": ["ALULA/21E"], "fcs": ["FC-006 ABBOT"], "generator": ["VP-20C"], "expansion": ["PULSE ARMOR"],
        }
        w_pa = _generate_weapon_loadouts(
            cands_pa, {"ap": 50, "speed": 50, "stagger": 50, "damage": 80, "en": 50, "stability": 50},
            max_loadouts=4, preset_id="pve_shield", archetype_id="energy_spec",
            locked={"rightArm": "HI-18: GU-A2"},
        )
        self.assertFalse(any(w4[1] == "HI-18: GU-A2" for w4 in w_pa))

        # upgrades error return includes owned_swaps, arena, arena_warnings
        u_err = compute_shop_upgrades(
            owned=DEMO_PRESETS["chapter1"]["owned"],
            excluded=DEMO_PRESETS["chapter1"]["owned"]["head"],
        )
        self.assertIn("owned_swaps", u_err)
        self.assertIn("arena", u_err)
        self.assertIn("arena_warnings", u_err)

    def test_arena_data_fixes(self) -> None:
        from backend.arena import get_arena, validate_arena_catalog

        self.assertEqual(validate_arena_catalog(), [])
        self.assertEqual(get_arena("arena_109")["enemy_loadout"]["leftBack"], "VP-61PS")
        self.assertNotIn("is_energy_heavy", get_arena("arena_120")["threat_flags"])
        self.assertEqual(get_arena("arena_203")["ac_name"], "MIND BETA")
        # Verified against EquipParamWeapon.param: 75000000=ASSAULT ARMOR, 75010000=PULSE ARMOR
        self.assertEqual(get_arena("arena_107")["enemy_loadout"]["expansion"], "ASSAULT ARMOR")
        self.assertEqual(get_arena("arena_112")["enemy_loadout"]["expansion"], "PULSE ARMOR")
        # Tactical summary mentions expansion even when opponent also has a shield
        self.assertIn("PULSE ARMOR", get_arena("arena_210")["tactical_summary"])
        self.assertIn("PULSE PROTECTION", get_arena("arena_104")["tactical_summary"])

    def test_pass2_fixes(self) -> None:
        from unittest.mock import patch
        from backend.arena import ARENA_LIST, validate_arena_catalog
        from backend.main import api_check_save
        from backend.optimizer import _generate_weapon_loadouts
        from backend.save_parser import infer_mission_progress
        from backend.upgrades import compute_shop_upgrades
        from fastapi import HTTPException

        # 1. save_parser: UnlockChapter prevents false Ch.4 escalation, and NG+ beats NG by cycle rank
        mp_ngp = infer_mission_progress({}, {6010: 1, 2025: 1}, {})
        self.assertEqual(mp_ngp["detection_mode"], "save_flags")
        from backend.missions import MISSION_CATALOG
        self.assertEqual(MISSION_CATALOG[mp_ngp["recommended_mission_id"]]["ng_cycle"], "NG+")

        ch2_inv = {k: list(v) for k, v in DEMO_PRESETS["chapter1"]["owned"].items()}
        ch2_inv["rightArm"].extend(["Vvc-760PR", "DF-GA-08 HU-BEN"])
        ch2_inv["legs"].append("EL-TL-10 FIRMEZA")
        ch2_inv["fcs"].append("FC-008 TALBOT")
        ch2_inv["booster"].append("ALULA/21E")
        mp_ch2_open = infer_mission_progress({2050: 0x13, 2120: 0}, {}, ch2_inv)
        self.assertEqual(mp_ch2_open["detection_mode"], "save_flags")
        self.assertEqual(mp_ch2_open["recommended_mission_id"], "ch2_infiltrate_grid_086")

        # Real AC6 MissionFlag=1 without MissionAchieve is open (not cleared),
        # and Loghunt rewards (UnlockChapter=None) must not override real Ch.3 save_flags.
        ch3_inv_with_loghunt = {k: list(v) for k, v in DEMO_PRESETS["midgame"]["owned"].items()}
        ch3_inv_with_loghunt["rightArm"].append("IA-C01W1: NEBULA")
        mp_ch3 = infer_mission_progress(
            {3043: 1, 3320: 1, 7950: 1, 3500: 0},
            {3043: 0},
            ch3_inv_with_loghunt,
        )
        self.assertEqual(mp_ch3["detection_mode"], "save_flags")
        self.assertEqual(mp_ch3["recommended_mission_id"], "ch3_eliminate_honest_brute")
        self.assertIn("ch3_attack_the_old_spaceport", mp_ch3["cleared_mission_ids"])
        self.assertEqual(
            mp_ch3["candidate_mission_ids"][:3],
            ["ch3_eliminate_honest_brute", "ch3_defend_the_old_spaceport", "ch3_historic_data_recovery"],
        )

        # 2. upgrades: both mission_id and arena_id returns error instead of raising
        u_both = compute_shop_upgrades(DEMO_PRESETS["chapter1"]["owned"], mission_id="ch1_illegal_entry", arena_id="arena_100")
        self.assertTrue(u_both["error"])

        # 3. upgrades: owned_swaps enforces can_fit_slot and survives a bad owned part
        bad_own = {k: list(v) for k, v in DEMO_PRESETS["chapter1"]["owned"].items()}
        bad_own["leftBack"].append("PB-033M ASHMEAD")
        bad_own["rightBack"].append("SG-027 ZIMMERMAN")
        bad_own["head"].append("NONEXISTENT_HEAD")
        u_sw = compute_shop_upgrades(
            bad_own,
            os_tuning={"weapon_bay": False},
            swap_style="no_swap",
            current_build=DEMO_PRESETS["chapter1"]["equipped"],
        )
        for sw in u_sw["owned_swaps"]:
            self.assertNotIn(sw["to_part"], ("PB-033M ASHMEAD", "SG-027 ZIMMERMAN"))

        # 4. main.api_check_save rejects empty path and returns exists=False when no saves exist
        with self.assertRaises(HTTPException) as ctx:
            api_check_save("")
        self.assertEqual(ctx.exception.status_code, 400)
        with patch("backend.main.discover_save_files", return_value=[]):
            self.assertEqual(api_check_save("C:\\missing\\AC60000.sl2"), {"exists": False, "mtime": None, "size": None})

        # 5. optimizer: AURORA missile_kite not falsely pruned under VE-20B + P12SML
        cands_au = {
            "rightArm": ["RF-024 TURNER", "(NOTHING)"],
            "leftArm": ["(NOTHING)"],
            "rightBack": ["IA-C01W3: AURORA"],
            "leftBack": ["IA-C01W3: AURORA"],
            "head": ["VP-44D"], "core": ["VP-40S"], "arms": ["VP-46D"], "legs": ["VP-422"],
            "booster": ["ALULA/21E"], "fcs": ["FCS-G2/P12SML"], "generator": ["VE-20B"], "expansion": ["PULSE ARMOR"],
        }
        w_au = _generate_weapon_loadouts(
            cands_au, {"ap": 50, "speed": 50, "stagger": 50, "damage": 80, "en": 50, "stability": 50},
            max_loadouts=4, preset_id="pve_auto", archetype_id="missile_kite", swap_style="no_swap",
        )
        self.assertIn(("RF-024 TURNER", "(NOTHING)", "IA-C01W3: AURORA", "IA-C01W3: AURORA"), w_au)

        # 6. arena: curated entries match CharaInitParam expansion IDs (75000000 = ASSAULT ARMOR)
        self.assertEqual(validate_arena_catalog(), [])
        for aid in ("arena_101", "arena_109", "arena_114", "arena_126", "arena_200", "arena_211"):
            a = next(x for x in ARENA_LIST if x["id"] == aid)
            self.assertEqual(a["enemy_loadout"]["expansion"], "ASSAULT ARMOR", aid)
        # Non-Unit name in weapon slot returns validation error instead of AttributeError
        orig_lb = ARENA_LIST[0]["enemy_loadout"]["leftBack"]
        try:
            ARENA_LIST[0]["enemy_loadout"]["leftBack"] = "HD-011 MELANDER"
            self.assertTrue(validate_arena_catalog())
        finally:
            ARENA_LIST[0]["enemy_loadout"]["leftBack"] = orig_lb


class TestStaticPagesSupport(unittest.TestCase):
    def test_core_api_imports_without_cryptography(self) -> None:
        import subprocess
        import sys

        code = (
            "import sys\n"
            "class BlockCrypto:\n"
            "    def find_spec(self, fullname, path, target=None):\n"
            "        if fullname == 'cryptography' or fullname.startswith('cryptography.'):\n"
            "            raise ImportError('cryptography blocked for test')\n"
            "        return None\n"
            "sys.meta_path.insert(0, BlockCrypto())\n"
            "from backend.core_api import make_meta_payload\n"
            "meta = make_meta_payload(has_local_save=False, is_static_pages=True)\n"
            "assert meta['is_static_pages'] is True\n"
            "assert meta['has_local_save'] is False\n"
            "print('OK')\n"
        )
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        self.assertIn("OK", proc.stdout)

    def test_save_parser_decrypt_fn_and_missing_crypto_error(self) -> None:
        import hashlib
        import subprocess
        import sys
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from backend.save_parser import CHECKSUM_TAIL, SL2_AES_KEY, _decrypt_entry

        def sec(name: str, payload: bytes) -> bytes:
            return name.encode("ascii").ljust(16, b"\x00") + struct.pack("<IIII", len(payload), 0, 0, 0) + payload

        eq = bytearray(0x2E0)
        struct.pack_into("<I", eq, 0xF0, 10010100)
        struct.pack_into("<I", eq, 0x134, 50000000)
        struct.pack_into("<IIII", eq, 0x290, 0x08000001, 10010100, 1, 1)
        gdm_payload = sec("EquipData", bytes(eq))
        pt = bytearray(b"\x00\x00\x00\x00" + sec("GameDataMan", gdm_payload))
        pad = (-len(pt) - CHECKSUM_TAIL) % 16
        pt.extend(b"\x00" * pad)
        md5 = hashlib.md5(pt[4:]).digest()
        pt.extend(md5 + b"\x00" * 0x0C)
        iv = b"\x02" * 16
        enc = Cipher(algorithms.AES(SL2_AES_KEY), modes.CBC(iv)).encryptor()
        blob = iv + enc.update(bytes(pt)) + enc.finalize()
        hdr = bytearray(0x60)
        hdr[:4] = b"BND4"
        struct.pack_into("<i", hdr, 0x0C, 1)
        struct.pack_into("<qI", hdr, 0x48, len(blob), 0x60)
        sl2_buf = bytes(hdr) + blob

        expected = parse_save_bytes(sl2_buf, source_label="synth.sl2")
        got = parse_save_bytes(sl2_buf, source_label="synth.sl2", decrypt_fn=_decrypt_entry)
        self.assertTrue(got["md5_ok"])
        self.assertEqual(got["owned"], expected["owned"])
        self.assertEqual(got["equipped"], expected["equipped"])

        # Without cryptography installed, calling _decrypt_entry must fail loudly
        code = (
            "import sys\n"
            "class BlockCrypto:\n"
            "    def find_spec(self, fullname, path, target=None):\n"
            "        if fullname == 'cryptography' or fullname.startswith('cryptography.'):\n"
            "            raise ImportError('cryptography blocked')\n"
            "        return None\n"
            "sys.meta_path.insert(0, BlockCrypto())\n"
            "from backend.save_parser import _decrypt_entry\n"
            "try:\n"
            "    _decrypt_entry(b'\\x00' * 64)\n"
            "except RuntimeError as e:\n"
            "    assert 'cryptography' in str(e).lower() or 'decrypt_fn' in str(e).lower(), str(e)\n"
            "    print('OK')\n"
            "else:\n"
            "    raise SystemExit('Expected RuntimeError')\n"
        )
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        self.assertIn("OK", proc.stdout)

    def test_core_api_validation_errors(self) -> None:
        from backend.core_api import make_demo_payload, run_optimize_payload, run_upgrades_payload

        with self.assertRaises(ValueError):
            run_optimize_payload({"mission_id": "a", "arena_id": "b"})
        with self.assertRaises(ValueError):
            run_optimize_payload({"swap_style": "bad"})
        with self.assertRaises(ValueError):
            run_upgrades_payload({"owned": {}, "max_chapter": 9})
        with self.assertRaises(ValueError):
            run_upgrades_payload({"owned": {}, "sort_by": "bad"})
        with self.assertRaises(KeyError):
            make_demo_payload("nope")

    def test_build_pages_bundle_layout(self) -> None:
        import tempfile
        from pathlib import Path
        from scripts.build_pages import RUNTIME_BACKEND_FILES, RUNTIME_DATA_FILES, build_pages

        with tempfile.TemporaryDirectory() as tmp:
            dist = build_pages(Path(tmp) / "dist")
            for rel in ("index.html", "style.css", "app.js", "pyodide-bridge.js", "py-worker.js", ".nojekyll"):
                self.assertTrue((dist / rel).is_file(), f"Missing dist/{rel}")

            html = (dist / "index.html").read_text(encoding="utf-8")
            self.assertIn("./style.css", html)
            self.assertNotIn("/static/", html)
            bridge_idx = html.index("./pyodide-bridge.js")
            app_idx = html.index("./app.js")
            self.assertLess(bridge_idx, app_idx)

            for fname in RUNTIME_BACKEND_FILES:
                self.assertTrue((dist / "py" / "backend" / fname).is_file(), f"Missing backend/{fname}")
            self.assertFalse((dist / "py" / "backend" / "main.py").exists())

            for fname in RUNTIME_DATA_FILES:
                self.assertTrue((dist / "py" / "data" / fname).is_file(), f"Missing data/{fname}")
            self.assertFalse((dist / "py" / "data" / "regulation.bin").exists())

        # Ensure pages/py-worker.js allowlists stay in sync with scripts/build_pages.py
        import re
        worker_src = (Path(__file__).resolve().parent.parent / "pages" / "py-worker.js").read_text(encoding="utf-8")
        for var_name, expected in (
            ("RUNTIME_BACKEND_FILES", list(RUNTIME_BACKEND_FILES)),
            ("RUNTIME_DATA_FILES", list(RUNTIME_DATA_FILES)),
        ):
            m = re.search(rf"const\s+{var_name}\s*=\s*\[(.*?)\];", worker_src, re.S)
            self.assertIsNotNone(m, f"Missing {var_name} in pages/py-worker.js")
            actual = re.findall(r'"([^"]+)"', m.group(1))
            self.assertEqual(actual, expected, f"{var_name} mismatch between build_pages.py and py-worker.js")

    def test_build_nexus_package_layout(self) -> None:
        import tempfile
        import zipfile
        from pathlib import Path
        from scripts.build_nexus_package import (
            RUNTIME_BACKEND_FILES,
            RUNTIME_DATA_FILES,
            RUNTIME_ROOT_FILES,
            RUNTIME_STATIC_FILES,
            build_nexus_package,
        )

        from scripts import build_pages as pages_mod
        self.assertEqual(set(RUNTIME_BACKEND_FILES), set(pages_mod.RUNTIME_BACKEND_FILES) | {"main.py"})
        self.assertEqual(RUNTIME_DATA_FILES, pages_mod.RUNTIME_DATA_FILES)
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = build_nexus_package(version="1.0.0", out_dir=Path(tmp))
            self.assertTrue(zip_path.is_file())
            self.assertEqual(zip_path.name, "ac6-build-optimizer-v1.0.0.zip")
            with zipfile.ZipFile(zip_path, "r") as zf:
                self.assertIsNone(zf.testzip())
                names = zf.namelist()
                self.assertTrue(names)
                for n in names:
                    self.assertTrue(n.startswith("ac6-build-optimizer/"), f"Bad root prefix: {n}")
                    self.assertNotIn("\\", n)
                    for forbidden in ("regulation.bin", ".sl2", "__pycache__", "/tests/", "/docs/", "/pages/", "/scripts/", "/dist/", "/.github/"):
                        self.assertNotIn(forbidden, n, f"Forbidden file in archive: {n}")
                expected = (
                    {f"ac6-build-optimizer/backend/{f}" for f in RUNTIME_BACKEND_FILES}
                    | {f"ac6-build-optimizer/data/{f}" for f in RUNTIME_DATA_FILES}
                    | {f"ac6-build-optimizer/static/{f}" for f in RUNTIME_STATIC_FILES}
                    | {f"ac6-build-optimizer/{f}" for f in RUNTIME_ROOT_FILES}
                )
                self.assertEqual(set(names), expected)

    def test_long_mission_sustain_and_low_volley_guard(self) -> None:
        from backend.missions import get_mission
        from backend.scoring import _explain_build, resolve_weights, score_build

        # Per-weapon volley and sustain classifications
        self.assertEqual(CATALOG.get("Unit", "SONGBIRDS")["_ammo_volleys"], 21.0)
        self.assertTrue(CATALOG.get("Unit", "SONGBIRDS")["_is_low_volley"])
        self.assertTrue(CATALOG.get("Unit", "IRIDIUM")["_is_low_volley"])
        self.assertTrue(CATALOG.get("Unit", "44-141 JVLN ALPHA")["_is_low_volley"])
        self.assertFalse(CATALOG.get("Unit", "44-141 JVLN ALPHA")["_is_sustain_weapon"])
        self.assertFalse(CATALOG.get("Unit", "VP-60LT")["_is_low_volley"])  # 52 deployed turrets
        self.assertTrue(CATALOG.get("Unit", "MA-J-200 RANSETSU-RF")["_is_sustain_weapon"])
        self.assertTrue(CATALOG.get("Unit", "Vvc-760PR")["_is_sustain_weapon"])
        self.assertTrue(CATALOG.get("Unit", "Vvc-703PM")["_is_sustain_weapon"])
        self.assertTrue(CATALOG.get("Unit", "BML-G2/P05MLT-10")["_is_sustain_weapon"])
        self.assertTrue(CATALOG.get("Unit", "HI-32: BU-TT/A")["_is_sustain_weapon"])
        self.assertFalse(CATALOG.get("Unit", "VE-60LCB")["_is_low_ammo"])

        m12 = get_mission("ch2_infiltrate_grid_086")
        assert m12 is not None
        os_wb = {"weapon_bay": True}
        low_build = {
            "rightArm": "IRIDIUM",
            "leftArm": "44-141 JVLN ALPHA",
            "rightBack": "44-141 JVLN ALPHA",
            "leftBack": "SONGBIRDS",
            "head": "HD-012 MELANDER C3",
            "core": "DF-BD-08 TIAN-QIANG",
            "arms": "AR-012 MELANDER C3",
            "legs": "VP-424",
            "booster": "BST-G2/P04",
            "fcs": "FCS-G2/P05",
            "generator": "VP-20D",
            "expansion": "PULSE ARMOR",
        }
        low_stats = compute_ac_stats(low_build, os_wb)
        self.assertEqual(low_stats["sustainWeaponCount"], 0)
        self.assertEqual(low_stats["lowVolleyCount"], 4)
        low_reasons = _explain_build(low_build, low_stats, "pve_mission", "tetra_artillery", mission=m12)
        self.assertFalse(any("Enough ammo for a long mission" in r for r in low_reasons), low_reasons)
        diag = analyze_build(low_build, low_stats, mission=m12)
        self.assertTrue(any("sustain weapon" in i["text"] for i in diag["issues"]), diag["issues"])

        sus_build = {**low_build, "leftArm": "MA-J-200 RANSETSU-RF"}
        sus_stats = compute_ac_stats(sus_build, os_wb)
        self.assertTrue(sus_stats["valid"], sus_stats)
        self.assertGreaterEqual(sus_stats["sustainWeaponCount"], 1)
        w = resolve_weights("pve_mission", m12["weights"])
        self.assertGreater(
            score_build(sus_stats, w, "pve_mission", "tetra_artillery", mission=m12),
            score_build(low_stats, w, "pve_mission", "tetra_artillery", mission=m12),
        )

        # Optimizer picks at least 1 sustain weapon and avoids stacking >2 low-volley cannons on M12
        for demo_key in ("midgame", "full"):
            res = optimize_builds(
                DEMO_PRESETS[demo_key]["owned"],
                mission_id="ch2_infiltrate_grid_086",
                preset_id="pve_mission",
                archetype="tetra_artillery",
                os_tuning=os_wb,
            )
            self.assertIsNone(res["error"])
            top_st = res["builds"][0]["stats"]
            self.assertGreaterEqual(top_st["sustainWeaponCount"], 1, f"{demo_key}: {res['builds'][0]['build']}")
            self.assertLessEqual(top_st["lowVolleyCount"], 2, f"{demo_key}: {res['builds'][0]['build']}")

    def test_hidden_parts_catalog_and_summary(self) -> None:
        import copy
        from unittest.mock import patch
        from backend.missions import MISSIONS_LIST, get_mission, summarize_mission, validate_missions_catalog

        self.assertEqual(validate_missions_catalog(), [])
        total_hidden = sum(len(m.get("hidden_parts") or []) for m in MISSIONS_LIST)
        self.assertEqual(total_hidden, 19)

        m12_sum = summarize_mission(get_mission("ch2_infiltrate_grid_086"))
        m12_hp = m12_sum["hidden_parts"]
        self.assertEqual(len(m12_hp), 4)
        self.assertEqual(
            {hp["name"] for hp in m12_hp},
            {"HC-3000 WRECKER", "CC-3000 WRECKER", "AC-3000 WRECKER", "2C-3000 WRECKER"},
        )
        self.assertEqual({hp["kind"] for hp in m12_hp}, {"Head", "Core", "Arms", "Legs"})
        self.assertTrue(all(isinstance(hp["hint"], str) and hp["hint"].strip() for hp in m12_hp))

        # ALT mission and Chapter 1 mission have no containers
        self.assertEqual(summarize_mission(get_mission("ch4_reach_the_coral_convergence_alt"))["hidden_parts"], [])
        self.assertEqual(summarize_mission(get_mission("ch1_illegal_entry"))["hidden_parts"], [])

        # Unit part resolves Description as kind
        m26_hp = summarize_mission(get_mission("ch3_eliminate_honest_brute"))["hidden_parts"]
        dt = next(hp for hp in m26_hp if hp["name"] == "WB-0010 DOUBLE TROUBLE")
        self.assertEqual(dt["kind"], "Chainsaw")

        # Validation catches unknown part, empty hint, non-list, and duplicate name
        base_m = copy.deepcopy(get_mission("ch2_infiltrate_grid_086"))
        for bad_hp, expected_sub in (
            ("not-a-list", "list"),
            ([{"name": "NONEXISTENT PART", "hint": "Somewhere"}], "Unknown part"),
            ([{"name": "HC-3000 WRECKER", "hint": "   "}], "hint"),
            ([{"name": "HC-3000 WRECKER", "hint": "A"}, {"name": "HC-3000 WRECKER", "hint": "B"}], "Duplicate"),
        ):
            bad_m = copy.deepcopy(base_m)
            bad_m["hidden_parts"] = bad_hp
            with patch("backend.missions.MISSIONS_LIST", [bad_m]):
                errs = validate_missions_catalog()
            self.assertTrue(any(expected_sub.lower() in e.lower() for e in errs), f"{bad_hp} -> {errs}")

    def test_charged_melee_punish_scores_pile_bunker_fairly(self) -> None:
        from backend.missions import get_mission
        from backend.scoring import resolve_weights, score_build

        base_f = {
            "rightArm": "SG-027 ZIMMERMAN",
            "rightBack": "SONGBIRDS",
            "leftBack": "BML-G1/P20MLT-04",
            "head": "HD-011 MELANDER",
            "core": "VP-40S",
            "arms": "VP-46D",
            "legs": "LG-011 MELANDER",
            "booster": "ALULA/21E",
            "fcs": "FC-006 ABBOT",
            "generator": "VP-20D",
            "expansion": "ASSAULT ARMOR",
        }
        st_pb = compute_ac_stats({**base_f, "leftArm": "PB-033M ASHMEAD"})
        st_bb = compute_ac_stats({**base_f, "leftArm": "HI-32: BU-TT/A"})
        self.assertGreater(st_pb["bestMeleePunishDmg"], st_bb["bestMeleePunishDmg"])
        self.assertGreater(st_pb["meleeChargeDirectBonus"], st_bb["meleeChargeDirectBonus"])
        # Displayed directDps stays uncharged
        self.assertLess(st_pb["directDps"], st_bb["directDps"])

        # Outside punish context, score_build ignores meleeChargeDirectBonus
        w = resolve_weights("pve_mission")
        st_no_bonus = {**st_pb, "meleeChargeDirectBonus": 0.0}
        self.assertEqual(
            score_build(st_pb, w, "pve_mission", "mid_kinetic"),
            score_build(st_no_bonus, w, "pve_mission", "mid_kinetic"),
        )

        # On M14 Sea Spider (midgame, melee_rush), Pile Bunker appears in Top 3
        m14 = get_mission("ch2_ocean_crossing")
        assert m14 is not None
        res = optimize_builds(
            DEMO_PRESETS["midgame"]["owned"],
            mission_id=m14["id"],
            preset_id="pve_boss",
            archetype="melee_rush",
            os_tuning={"weapon_bay": True},
        )
        self.assertIsNone(res["error"])
        self.assertTrue(any("PB-033M ASHMEAD" in b["build"].values() for b in res["builds"][:3]))

    def test_pistol_and_mid_rifle_range_mismatch_and_mid_kinetic_guard(self) -> None:
        from backend.stats import is_arm_range_mismatch

        coq = CATALOG.get("Unit", "HG-003 COQUILLETT")
        rf = CATALOG.get("Unit", "MA-J-200 RANSETSU-RF")
        sampu = CATALOG.get("Unit", "MA-E-211 SAMPU")
        ludlow = CATALOG.get("Unit", "MG-014 LUDLOW")
        self.assertTrue(is_arm_range_mismatch(coq, rf))
        self.assertTrue(is_arm_range_mismatch(sampu, rf))
        self.assertFalse(is_arm_range_mismatch(ludlow, rf))

        for demo in ("chapter1", "full"):
            res = optimize_builds(
                DEMO_PRESETS[demo]["owned"],
                archetype="mid_kinetic",
                preset_id="pve_mission",
                os_tuning={"weapon_bay": True},
            )
            self.assertIsNone(res["error"])
            for b in res["builds"][:3]:
                self.assertFalse(
                    {b["build"]["rightArm"], b["build"]["leftArm"]} >= {"MA-J-200 RANSETSU-RF", "HG-003 COQUILLETT"}
                    or {b["build"]["rightArm"], b["build"]["leftArm"]} >= {"MA-J-200 RANSETSU-RF", "MA-E-211 SAMPU"},
                    f"{demo}: {b['build']}",
                )

    def test_non_tracking_mismatch_skip_and_chainsaw_whiff_penalty(self) -> None:
        from backend.missions import get_mission
        from backend.stats import is_arm_range_mismatch

        rf = CATALOG.get("Unit", "MA-J-200 RANSETSU-RF")
        eule = CATALOG.get("Unit", "EULE/60D")
        bad_cook = CATALOG.get("Unit", "WB-0000 BAD COOK")
        self.assertFalse(is_arm_range_mismatch(eule, rf))
        self.assertFalse(is_arm_range_mismatch(bad_cook, rf))

        # Chainsaw no longer tops CEL 240 (M38) or STRIDER (M07) in full sandbox melee_rush
        for mid in ("ch4_reach_the_coral_convergence", "ch1_destroy_the_weaponized_mining_ship"):
            m = get_mission(mid)
            assert m is not None
            res = optimize_builds(
                DEMO_PRESETS["full"]["owned"],
                mission_id=mid,
                preset_id="pve_boss",
                archetype="melee_rush",
                os_tuning={"weapon_bay": True},
                top_k=3,
            )
            self.assertIsNone(res["error"])
            self.assertNotIn("WB-0010 DOUBLE TROUBLE", res["builds"][0]["build"].values(), f"{mid}: {res['builds'][0]['build']}")

    def test_bay_tax_does_not_double_penalize_wait_frac_for_single_shot(self) -> None:
        from backend.arena import get_arena
        from backend.scoring import score_build

        hawkins = get_arena("arena_109")
        assert hawkins is not None
        b1 = {
            "rightArm": "HG-003 COQUILLETT", "leftArm": "Vvc-770LB",
            "rightBack": "44-141 JVLN ALPHA", "leftBack": "HI-16: GU-Q1",
            "head": "AH-J-124 BASHO", "core": "DF-BD-08 TIAN-QIANG",
            "arms": "AR-012 MELANDER C3", "legs": "LG-011 MELANDER",
            "fcs": "FC-006 ABBOT", "generator": "VP-20C",
            "booster": "FLUEGEL/21Z", "expansion": "ASSAULT ARMOR",
        }
        b4 = {
            "rightArm": "SG-027 ZIMMERMAN", "leftArm": "HI-32: BU-TT/A",
            "rightBack": "44-141 JVLN ALPHA", "leftBack": "HI-16: GU-Q1",
            "head": "AH-J-124 BASHO", "core": "VP-40S",
            "arms": "VP-46S", "legs": "LG-011 MELANDER",
            "fcs": "FC-006 ABBOT", "generator": "VP-20C",
            "booster": "FLUEGEL/21Z", "expansion": "ASSAULT ARMOR",
        }
        w = {"ap": 55, "speed": 72, "stagger": 85, "damage": 90, "en": 72, "stability": 60}
        os_t = {"weapon_bay": True}
        for style in ("casual", "balanced", "pro"):
            sc1 = score_build(compute_ac_stats(b1, os_t, swap_style=style), w, "pve_shield", "pulse_breaker", hawkins, True)
            sc4 = score_build(compute_ac_stats(b4, os_t, swap_style=style), w, "pve_shield", "pulse_breaker", hawkins, True)
            self.assertGreater(sc4, sc1, f"style={style}: B4={sc4} should beat B1={sc1}")

        # bayWaitFrac is already priced into u_arm/u_back duty cycle, so changing it alone must not double-penalize score
        st_base = compute_ac_stats(b4, os_t, swap_style="balanced")
        self.assertEqual(
            score_build({**st_base, "bayWaitFrac": 0.0}, w, "pve_shield", "pulse_breaker", hawkins, True),
            score_build({**st_base, "bayWaitFrac": 0.9}, w, "pve_shield", "pulse_breaker", hawkins, True),
        )

    def test_en_score_penalizes_tian_qiang_supply_and_booster_adj(self) -> None:
        from backend.scoring import score_build

        base = {
            "rightArm": "HG-003 COQUILLETT", "leftArm": "Vvc-770LB",
            "rightBack": "44-141 JVLN ALPHA", "leftBack": "HI-16: GU-Q1",
            "head": "AH-J-124 BASHO", "legs": "LG-011 MELANDER",
            "fcs": "FC-006 ABBOT", "generator": "VP-20C",
            "booster": "FLUEGEL/21Z", "expansion": "ASSAULT ARMOR",
        }
        en_only = {"ap": 0, "speed": 0, "stagger": 0, "damage": 0, "en": 100, "stability": 0}
        st_vp = compute_ac_stats({**base, "core": "VP-40S", "arms": "VP-46S"})
        st_tq = compute_ac_stats({**base, "core": "DF-BD-08 TIAN-QIANG", "arms": "AR-012 MELANDER C3"})
        # Compare identical stats differing only in B1/B4 EN metrics so en_only isolates s_en
        shared = {
            **st_vp,
            "bayPairCount": 0, "recoilLoad": 0.0, "armsRecoilControl": 200,
            "armsMeleeSpec": 100, "goodChargeCount": 0, "isDeadweight": False,
        }
        vp_en = {
            **shared,
            "enSupplyEfficiency": 7033, "fullRechargeTime": 1.41,
            "enRechargeDelay": 1.00, "qbENConsumption": 588,
        }
        tq_en = {
            **shared,
            "enSupplyEfficiency": 7838, "fullRechargeTime": 1.69,
            "enRechargeDelay": 1.33, "qbENConsumption": 744,
        }
        sc_vp = score_build(vp_en, en_only, "pve_mission")
        sc_tq = score_build(tq_en, en_only, "pve_mission")
        self.assertGreater(sc_vp, sc_tq, f"VP-40S ({sc_vp}) should beat TIAN-QIANG ({sc_tq}) on EN score")

    def test_good_charge_melee_gated_to_punish_context(self) -> None:
        from backend.scoring import resolve_weights, score_build

        b_lb = {
            "rightArm": "HG-003 COQUILLETT", "leftArm": "Vvc-770LB",
            "rightBack": "44-141 JVLN ALPHA", "leftBack": "HI-16: GU-Q1",
            "head": "AH-J-124 BASHO", "core": "VP-40S",
            "arms": "VP-46S", "legs": "LG-011 MELANDER",
            "fcs": "FC-006 ABBOT", "generator": "VP-20C",
            "booster": "FLUEGEL/21Z", "expansion": "ASSAULT ARMOR",
        }
        st = compute_ac_stats(b_lb)
        self.assertGreaterEqual(st["goodChargeCount"], 1)
        self.assertEqual(st["goodRangedChargeCount"], 0)
        w = resolve_weights("pve_shield")
        st_zero = {**st, "goodChargeCount": 0, "bestChargeDirectDps": 0.0}
        self.assertEqual(
            score_build(st, w, "pve_shield", "pulse_breaker"),
            score_build(st_zero, w, "pve_shield", "pulse_breaker"),
        )
        self.assertGreater(
            score_build(st, w, "pve_boss", "melee_rush"),
            score_build(st_zero, w, "pve_boss", "melee_rush"),
        )

    def test_short_range_and_pellet_spread_pve_hit_factor(self) -> None:
        s16 = CATALOG.get("Unit", "WR-0777 SWEET SIXTEEN")
        hald = CATALOG.get("Unit", "SG-026 HALDEMAN")
        zim = CATALOG.get("Unit", "SG-027 ZIMMERMAN")
        coq = CATALOG.get("Unit", "HG-003 COQUILLETT")
        # 102m tight Zimmerman stays at 1.0; shorter range / 13-pellet Sweet Sixteen scales down realistically
        self.assertEqual(zim["_pve_hit_factor"], 1.0)
        self.assertLess(s16["_pve_hit_factor"], hald["_pve_hit_factor"])
        self.assertLess(hald["_pve_hit_factor"], zim["_pve_hit_factor"])
        self.assertGreaterEqual(hald["_pve_hit_factor"], 0.90)
        self.assertGreaterEqual(coq["_pve_hit_factor"], 0.90)
        # On sustained direct DPS and stagger, wide 76m Sweet Sixteen no longer beats 102m Zimmerman
        self.assertLess(s16["_direct_dps"], zim["_direct_dps"])
        self.assertLess(s16["_acc_ips"], zim["_acc_ips"])
        # Workhorse stagger pistols/shotguns retain stagger_setup tag
        self.assertIn("stagger_setup", hald["_pairing_tags"])
        self.assertIn("stagger_setup", coq["_pairing_tags"])

    def test_select_diverse_keeps_best_frame_for_distinct_weapons(self) -> None:
        from backend.optimizer import _select_diverse

        b_hald = {
            "rightArm": "SG-026 HALDEMAN",
            "leftArm": "Vvc-770LB",
            "rightBack": "Vvc-703PM",
            "leftBack": "Vvc-703PM",
            "head": "HD-011 MELANDER",
            "core": "VP-40S",
            "arms": "AA-J-123 BASHO",
            "legs": "06-041 MIND ALPHA",
            "fcs": "FC-008 TALBOT",
            "generator": "VP-20D",
            "booster": "ALULA/21E",
            "expansion": "ASSAULT ARMOR",
        }
        b_zim_best = {**b_hald, "rightArm": "SG-027 ZIMMERMAN"}
        b_zim_worse = {
            **b_zim_best,
            "fcs": "FCS-G2/P10SLT",
            "generator": "VP-20C",
            "booster": "FLUEGEL/21Z",
        }
        st = compute_ac_stats(b_hald)
        picked = _select_diverse(
            [
                (118.0, b_hald, st, "melee_rush"),
                (117.5, b_zim_best, st, "melee_rush"),
                (116.8, b_zim_worse, st, "melee_rush"),
            ],
            top_k=2,
            prefer_archetype_spread=True,
        )
        self.assertEqual(len(picked), 2)
        self.assertEqual(picked[1][1]["rightArm"], "SG-027 ZIMMERMAN")
        self.assertEqual(picked[1][1]["fcs"], "FC-008 TALBOT")
        self.assertEqual(picked[1][1]["generator"], "VP-20D")

    def test_zimmerman_outranks_haldeman_on_same_melee_rush_frame(self) -> None:
        from backend.missions import get_mission
        from backend.scoring import score_build

        m16 = get_mission("ch3_attack_the_refueling_base")
        self.assertIsNotNone(m16)
        w = {k: float(v) for k, v in m16["weights"].items()}
        frame = {
            "leftArm": "Vvc-770LB",
            "rightBack": "Vvc-703PM",
            "leftBack": "Vvc-703PM",
            "head": "HD-011 MELANDER",
            "core": "VP-40S",
            "arms": "AA-J-123 BASHO",
            "legs": "06-041 MIND ALPHA",
            "fcs": "FC-008 TALBOT",
            "generator": "VP-20D",
            "booster": "ALULA/21E",
            "expansion": "ASSAULT ARMOR",
        }
        st_hald = compute_ac_stats({**frame, "rightArm": "SG-026 HALDEMAN"}, swap_style="balanced")
        st_zim = compute_ac_stats({**frame, "rightArm": "SG-027 ZIMMERMAN"}, swap_style="balanced")
        st_s16 = compute_ac_stats({**frame, "rightArm": "WR-0777 SWEET SIXTEEN"}, swap_style="balanced")
        st_maj = compute_ac_stats({**frame, "rightArm": "MAJESTIC"}, swap_style="balanced")
        self.assertGreater(st_zim["bestMobileShotImpact"], st_hald["bestMobileShotImpact"])
        self.assertEqual(st_maj["bestMobileShotImpact"], 0.0)
        sc_hald = score_build(st_hald, w, "pve_mission", "melee_rush", mission=m16, use_mission_preset=True)
        sc_zim = score_build(st_zim, w, "pve_mission", "melee_rush", mission=m16, use_mission_preset=True)
        sc_s16 = score_build(st_s16, w, "pve_mission", "melee_rush", mission=m16, use_mission_preset=True)
        self.assertGreater(sc_zim, sc_hald)
        self.assertGreater(sc_hald, sc_s16)

    def test_m17_optimizer_never_recommends_lower_than_current_zimmerman_build(self) -> None:
        owned = {
            "rightArm": [
                "SG-026 HALDEMAN", "SG-027 ZIMMERMAN", "WR-0777 SWEET SIXTEEN",
                "HG-003 COQUILLETT", "MA-E-210 ETSUJIN", "MG-014 LUDLOW",
                "HI-16: GU-Q1", "MA-J-200 RANSETSU-RF", "RF-024 TURNER",
            ],
            "leftArm": [
                "SG-026 HALDEMAN", "SG-027 ZIMMERMAN", "WR-0777 SWEET SIXTEEN",
                "HG-003 COQUILLETT", "Vvc-770LB", "HI-32: BU-TT/A",
                "PB-033M ASHMEAD", "VE-67LLA",
            ],
            "rightBack": [
                "BML-G1/P32DUO-03", "BML-G1/P20MLT-04", "BML-G2/P03MLT-06",
                "Vvc-703PM", "SONGBIRDS", "VE-60SNA",
            ],
            "leftBack": [
                "BML-G1/P32DUO-03", "BML-G1/P20MLT-04", "BML-G2/P03MLT-06",
                "Vvc-703PM", "SONGBIRDS", "VE-60SNA",
            ],
            "head": ["HD-011 MELANDER", "VP-44S"],
            "core": ["VP-40S", "BD-011 MELANDER"],
            "arms": ["AA-J-123 BASHO", "VP-46S"],
            "legs": ["LG-011 MELANDER", "06-041 MIND ALPHA"],
            "fcs": ["FC-006 ABBOT", "FC-008 TALBOT", "FCS-G1/P01", "FCS-G2/P05", "FCS-G2/P10SLT", "FCS-G2/P12SML"],
            "generator": ["VP-20D", "VP-20C"],
            "booster": ["ALULA/21E", "FLUEGEL/21Z"],
            "expansion": ["ASSAULT ARMOR", "PULSE ARMOR"],
        }
        current = {
            "rightArm": "SG-027 ZIMMERMAN",
            "leftArm": "Vvc-770LB",
            "rightBack": "BML-G1/P32DUO-03",
            "leftBack": "BML-G1/P32DUO-03",
            "head": "HD-011 MELANDER",
            "core": "VP-40S",
            "arms": "AA-J-123 BASHO",
            "legs": "LG-011 MELANDER",
            "fcs": "FCS-G2/P10SLT",
            "generator": "VP-20D",
            "booster": "ALULA/21E",
            "expansion": "ASSAULT ARMOR",
        }
        res = optimize_builds(
            owned=owned,
            preset_id="pve_boss",
            mission_id="ch3_eliminate_vvii",
            use_mission_preset=True,
            archetype="melee_rush",
            os_tuning={"weapon_bay": True},
            current_build=current,
            swap_style="balanced",
            top_k=5,
        )
        self.assertIsNone(res["error"])
        self.assertGreaterEqual(
            res["builds"][0]["score"],
            res["baseline"]["score"],
            f"Top build {res['builds'][0]['build']} ({res['builds'][0]['score']}) scored below baseline ({res['baseline']['score']})",
        )
        self.assertEqual(res["builds"][0]["build"]["rightArm"], "SG-027 ZIMMERMAN")

        # Also verify _generate_weapon_loadouts collapses arm/back Weapon Bay swaps
        from backend.optimizer import _build_candidates, _weapon_set_sig
        cands = _build_candidates(owned, {}, set(), None, True)
        ll = _generate_weapon_loadouts(
            cands,
            {"ap": 55, "speed": 80, "stagger": 90, "damage": 90, "en": 75, "stability": 60},
            max_loadouts=6,
            preset_id="pve_boss",
            archetype_id="melee_rush",
            swap_style="balanced",
        )
        wsigs = [
            _weapon_set_sig({"rightArm": c[0], "leftArm": c[1], "rightBack": c[2], "leftBack": c[3]})
            for c in ll
        ]
        self.assertEqual(len(wsigs), len(set(wsigs)), f"Duplicate Weapon Bay swaps in loadouts: {ll}")

    def test_full_audit_regressions(self) -> None:
        from backend.scoring import score_build
        from backend.stats import normalize_os_tuning

        # 1. bayWaitFrac averages across sides (<= 1.0)
        dual_bay = {
            "rightArm": "DF-BA-06 XUAN-GE",
            "leftArm": "DF-BA-06 XUAN-GE",
            "rightBack": "MAJESTIC",
            "leftBack": "MAJESTIC",
            "head": "HD-011 MELANDER",
            "core": "BD-011 MELANDER",
            "arms": "AR-011 MELANDER",
            "legs": "LG-022T BORNEMISSZA",
            "booster": None,
            "fcs": "FC-006 ABBOT",
            "generator": "VP-20D",
            "expansion": None,
        }
        st_on = compute_ac_stats(dual_bay, {"weapon_bay": True})
        self.assertEqual(st_on["bayPairCount"], 2)
        self.assertLessEqual(st_on["bayWaitFrac"], 1.0)

        # 2. Non-string slot value raises ValueError; normalize_os_tuning rejects non-dict & bool levels
        with self.assertRaises(ValueError):
            compute_ac_stats({**dual_bay, "head": []})
        self.assertEqual(normalize_os_tuning("not_a_dict")["kinetic"], 0)  # type: ignore[arg-type]
        self.assertEqual(normalize_os_tuning({"kinetic": True})["kinetic"], 0)

        # 3. score_build handles all-zero weights without ZeroDivisionError
        sc0 = score_build(st_on, {k: 0.0 for k in ("ap", "speed", "stagger", "damage", "en", "stability")}, "pve_mission")
        self.assertIsInstance(sc0, float)

        # 4. _build_candidates allows dropping overloaded back weapon to (NOTHING)
        tight_owned = {
            **DEMO_PRESETS["chapter1"]["owned"],
            "rightArm": ["SG-027 ZIMMERMAN"],
            "leftArm": [],
            "rightBack": ["VE-60LCA"],
            "leftBack": [],
            "legs": ["NACHTREIHER/42E"],
        }
        res_drop = optimize_builds(tight_owned, locked={"rightArm": "SG-027 ZIMMERMAN"}, os_tuning={"weapon_bay": False})
        self.assertIsNone(res_drop["error"])

        # 5. Missing booster with non-Tank legs reports explicit booster error
        no_bst = {**DEMO_PRESETS["chapter1"]["owned"], "booster": []}
        res_bst = optimize_builds(no_bst)
        self.assertIn("booster", res_bst["error"].lower())

        # 6. upgrades: excluded required weapon never grants +40.0 in owned_swaps
        worm_cur = {
            **DEMO_PRESETS["full"]["equipped"],
            "rightBack": "VE-60SNA",
            "leftBack": "VE-60SNA",
        }
        up_ex = compute_shop_upgrades(
            DEMO_PRESETS["full"]["owned"],
            mission_id="ch3_destroy_the_ice_worm",
            excluded=["VE-60SNA"],
            current_build=worm_cur,
        )
        for sw in up_ex["owned_swaps"]:
            opt_chk = optimize_builds(
                DEMO_PRESETS["full"]["owned"],
                mission_id="ch3_destroy_the_ice_worm",
                excluded=["VE-60SNA"],
                current_build={**worm_cur, sw["slot"]: None if sw["to_part"] == "(NOTHING)" else sw["to_part"]},
                top_k=1,
            )
            self.assertAlmostEqual(sw["score"], opt_chk["baseline"]["score"], places=2)


class TestThrowerAndSpecialMissions(unittest.TestCase):
    def test_manual_short_aoe_flags_and_diagnostics(self) -> None:
        from backend.missions import get_mission
        from backend.stats import CATALOG, analyze_build, compute_ac_stats, is_aerial_mission

        tai = CATALOG.get("Unit", "DF-ET-09 TAI-YANG-SHOU")
        self.assertTrue(tai["_is_short_non_tracking"])
        self.assertTrue(tai["_is_manual_short_aoe"])
        self.assertAlmostEqual(tai["_pve_hit_factor"], 0.65, places=2)
        self.assertAlmostEqual(tai["_dps"], 239.45, delta=0.1)
        self.assertAlmostEqual(tai["_direct_dps"], 454.96, delta=0.1)
        self.assertAlmostEqual(tai["_ips"], 174.03, delta=0.1)
        self.assertAlmostEqual(tai["_acc_ips"], 136.29, delta=0.1)
        self.assertNotIn("solo_reliable", tai["_pairing_tags"])
        self.assertNotIn("stagger_setup", tai["_pairing_tags"])

        cook = CATALOG.get("Unit", "WB-0000 BAD COOK")
        self.assertTrue(cook["_is_short_non_tracking"])
        self.assertFalse(cook["_is_manual_short_aoe"])
        self.assertAlmostEqual(cook["_pve_hit_factor"], 1.0, places=2)

        for name in ("SB-033M MORLEY", "VP-60LCD", "44-143 HMMR", "EULE/60D"):
            u = CATALOG.get("Unit", name)
            self.assertFalse(u["_is_short_non_tracking"], name)
            self.assertFalse(u["_is_manual_short_aoe"], name)

        base = {
            "head": "HD-011 MELANDER",
            "core": "BD-011 MELANDER",
            "arms": "AC-2000 TOOL ARM",
            "legs": "LG-011 MELANDER",
            "booster": "BST-G2/P04",
            "fcs": "FC-008 TALBOT",
            "generator": "VP-20D",
            "rightArm": "WB-0000 BAD COOK",
            "leftArm": "DF-ET-09 TAI-YANG-SHOU",
            "rightBack": None,
            "leftBack": None,
            "expansion": "ASSAULT ARMOR",
        }
        st_both = compute_ac_stats(base)
        self.assertEqual(st_both["manualShortAoeCount"], 1)
        self.assertEqual(st_both["shortNonTrackingCount"], 2)

        # Preserve TAI-YANG-SHOU Explosive OS scaling & Melee Spec exemption
        t_tool = compute_ac_stats({**base, "rightArm": None, "generator": "DF-GN-02 LING-TAI"})
        t_basho = compute_ac_stats({**base, "rightArm": None, "arms": "AA-J-123 BASHO", "generator": "DF-GN-02 LING-TAI"})
        t_os = compute_ac_stats({**base, "rightArm": None, "generator": "DF-GN-02 LING-TAI"}, {"explosive": 5})
        self.assertAlmostEqual(t_tool["dps"], t_basho["dps"], places=1)
        self.assertGreater(t_os["dps"], t_tool["dps"])
        # Charge-mode DPS reflects 0.65 hit factor once (no double scaling; fallback cycle = 0.8 + 3.1s)
        self.assertAlmostEqual(tai["_chg_dps"], (1142.0 / 3.9) * 0.65, delta=0.5)

        m43 = get_mission("ch5_breach_the_karman_line")
        m10 = get_mission("ch1_investigate_baws_arsenal_no_2")
        self.assertTrue(is_aerial_mission(m43))
        self.assertFalse(is_aerial_mission(m10))

        # M43 suppresses EN-flow/drain tips for WLT 001, JOSO, GILLS, MULE, and low-EN-ratio VE-20B/C
        m43_en_trap = {
            **base,
            "rightArm": "MA-J-200 RANSETSU-RF",
            "leftArm": "MA-J-200 RANSETSU-RF",
            "legs": "VP-424",
            "core": "CC-2000 ORBITER",
            "fcs": "IB-C03F: WLT 001",
            "generator": "AG-J-098 JOSO",
            "booster": "BC-0400 MULE",
        }
        txt_m43_a = " ".join(i["text"] for i in analyze_build(m43_en_trap, compute_ac_stats(m43_en_trap), mission=m43)["issues"])
        self.assertNotIn("WLT 001", txt_m43_a)
        self.assertNotIn("ORBITER", txt_m43_a)
        self.assertNotIn("JOSO", txt_m43_a)
        self.assertNotIn("MULE", txt_m43_a)

        m43_gills_ve = {
            **base,
            "rightArm": "MA-J-200 RANSETSU-RF",
            "leftArm": "MA-J-200 RANSETSU-RF",
            "legs": "EL-TL-10 FIRMEZA",
            "core": "NACHTREIHER/40E",
            "arms": "EL-TA-10 FIRMEZA",
            "booster": "IA-C01B: GILLS",
            "generator": "VE-20C",
        }
        txt_m43_b = " ".join(i["text"] for i in analyze_build(m43_gills_ve, compute_ac_stats(m43_gills_ve), mission=m43)["issues"])
        self.assertNotIn("GILLS", txt_m43_b)
        self.assertNotIn("EN flow", txt_m43_b)

        # High-EN weapon ratio with low EN Spec still warns on M43
        m43_en_guns = {
            **base,
            "rightArm": "Vvc-760PR",
            "leftArm": "Vvc-760PR",
            "generator": "VP-20D",
        }
        txt_m43_en = " ".join(i["text"] for i in analyze_build(m43_en_guns, compute_ac_stats(m43_en_guns), mission=m43)["issues"])
        self.assertIn("EN Firearm Spec", txt_m43_en)

        # Aerial tips for manual short-range AoE vs ultra-short non-tracking
        tai_m43 = {**base, "rightArm": "MA-J-200 RANSETSU-RF", "leftArm": "DF-ET-09 TAI-YANG-SHOU"}
        txt_tai = " ".join(i["text"] for i in analyze_build(tai_m43, compute_ac_stats(tai_m43), mission=m43)["issues"]).lower()
        self.assertIn("aerial", txt_tai)
        self.assertIn("hard firing stance", txt_tai)

        cook_m43 = {**base, "rightArm": "WB-0000 BAD COOK", "leftArm": "MA-J-200 RANSETSU-RF"}
        txt_cook = " ".join(i["text"] for i in analyze_build(cook_m43, compute_ac_stats(cook_m43), mission=m43)["issues"]).lower()
        self.assertIn("aerial", txt_cook)
        self.assertIn("130m", txt_cook)

    def test_thrower_aerial_stealth_and_infinite_en_scoring(self) -> None:
        from backend.missions import get_mission
        from backend.scoring import _unit_quick_score, resolve_weights, score_build
        from backend.stats import compute_ac_stats

        m43 = get_mission("ch5_breach_the_karman_line")
        m10 = get_mission("ch1_investigate_baws_arsenal_no_2")

        # infinite_en ignores custom EN weight and maxABDuration even when use_mission_preset=False
        base_tank = {
            "head": "HD-011 MELANDER",
            "core": "BD-011 MELANDER",
            "arms": "AR-011 MELANDER",
            "legs": "LG-022T BORNEMISSZA",
            "booster": None,
            "fcs": "FC-008 TALBOT",
            "generator": "VP-20D",
            "rightArm": "MA-J-200 RANSETSU-RF",
            "leftArm": "MA-J-200 RANSETSU-RF",
            "rightBack": "SB-033M MORLEY",
            "leftBack": "SB-033M MORLEY",
            "expansion": "PULSE ARMOR",
        }
        st_tank = compute_ac_stats(base_tank)
        st_tank_low_ab = {**st_tank, "maxABDuration": 0.5}
        w_en0 = resolve_weights("pve_boss", {"en": 0})
        w_en100 = resolve_weights("pve_boss", {"en": 100})
        self.assertEqual(
            score_build(st_tank, w_en0, "pve_boss", mission=m43, use_mission_preset=False),
            score_build(st_tank, w_en100, "pve_boss", mission=m43, use_mission_preset=False),
        )
        self.assertEqual(
            score_build(st_tank, w_en100, "pve_boss", mission=m43, use_mission_preset=False),
            score_build(st_tank_low_ab, w_en100, "pve_boss", mission=m43, use_mission_preset=False),
        )

        # ENOutput / enShortfall is still enforced on M43
        en_short = {
            **base_tank,
            "legs": "06-041 MIND ALPHA",
            "booster": "IB-C03B: NGI 001",
            "core": "IA-C01C: EPHEMERA",
            "generator": "VE-20B",
            "rightArm": "Vvc-760PR",
            "leftArm": "Vvc-760PR",
            "rightBack": "VP-60LCD",
            "leftBack": "VP-60LCD",
        }
        st_short = compute_ac_stats(en_short)
        self.assertTrue(st_short["enShortfall"])
        self.assertEqual(score_build(st_short, w_en0, "pve_boss", mission=m43, use_mission_preset=True), -1e9)

        # _unit_quick_score keeps artillery/mid_kinetic/missile_kite clear of TAI-YANG-SHOU and penalizes on M43
        w_m43 = resolve_weights(m43["preset_base"], m43["weights"])
        for arch in ("tetra_artillery", "mid_kinetic", "missile_kite"):
            q_tai = _unit_quick_score("DF-ET-09 TAI-YANG-SHOU", w_m43, "pve_boss", arch, mission=m43, use_mission_preset=True)
            q_mor = _unit_quick_score("SB-033M MORLEY", w_m43, "pve_boss", arch, mission=m43, use_mission_preset=True)
            q_jvl = _unit_quick_score("44-141 JVLN ALPHA", w_m43, "pve_boss", arch, mission=m43, use_mission_preset=True)
            self.assertGreater(max(q_mor, q_jvl), q_tai + 40.0, arch)
        m43_ground = {**m43, "recommended_traits": ["stagger_punish", "burst_damage"], "enemies": {"tags": ["ac_duel"]}}
        q_tai_ground = _unit_quick_score("DF-ET-09 TAI-YANG-SHOU", w_m43, "pve_boss", "melee_rush", mission=m43_ground, use_mission_preset=True)
        q_tai_m43 = _unit_quick_score("DF-ET-09 TAI-YANG-SHOU", w_m43, "pve_boss", "melee_rush", mission=m43, use_mission_preset=True)
        # -70 aerial penalty minus +44 aoe_bonus withheld for short non-tracking on aerial missions
        self.assertAlmostEqual(q_tai_m43 - q_tai_ground, -114.0, places=2)
        q_cook_ground = _unit_quick_score("WB-0000 BAD COOK", w_m43, "pve_boss", "melee_rush", mission=m43_ground, use_mission_preset=True)
        q_cook_m43 = _unit_quick_score("WB-0000 BAD COOK", w_m43, "pve_boss", "melee_rush", mission=m43, use_mission_preset=True)
        self.assertAlmostEqual(q_cook_m43 - q_cook_ground, -79.0, places=2)

        # score_build archetype & aerial penalties (isolated deltas)
        base_st = {**st_tank, "legType": "Tetrapod", "aoeWeaponCount": 0, "manualShortAoeCount": 0, "shortNonTrackingCount": 0}
        self.assertAlmostEqual(
            score_build({**base_st, "manualShortAoeCount": 1}, w_en0, "pve_boss", "tetra_artillery")
            - score_build(base_st, w_en0, "pve_boss", "tetra_artillery"),
            -8.0,
            places=2,
        )
        self.assertAlmostEqual(
            score_build({**base_st, "manualShortAoeCount": 1}, w_en0, "pve_boss", "missile_kite")
            - score_build(base_st, w_en0, "pve_boss", "missile_kite"),
            -8.0,
            places=2,
        )
        self.assertAlmostEqual(
            score_build({**base_st, "manualShortAoeCount": 1}, w_en0, "pve_boss", "mid_kinetic")
            - score_build(base_st, w_en0, "pve_boss", "mid_kinetic"),
            -5.0,
            places=2,
        )
        self.assertAlmostEqual(
            score_build({**base_st, "manualShortAoeCount": 1, "shortNonTrackingCount": 1}, w_m43, "pve_boss", "melee_rush", mission=m43, use_mission_preset=True)
            - score_build(base_st, w_m43, "pve_boss", "melee_rush", mission=m43, use_mission_preset=True),
            -5.0,
            places=2,
        )
        self.assertAlmostEqual(
            score_build({**base_st, "manualShortAoeCount": 0, "shortNonTrackingCount": 1}, w_m43, "pve_boss", "melee_rush", mission=m43, use_mission_preset=True)
            - score_build(base_st, w_m43, "pve_boss", "melee_rush", mission=m43, use_mission_preset=True),
            -2.5,
            places=2,
        )

        # stealth_enemies rewards fast scan even with 0 homing weapons and use_mission_preset=False
        st_no_msl = {**st_tank, "homingWeaponCount": 0, "scanStandbyTime": 3.6}
        st_no_msl_slow = {**st_tank, "homingWeaponCount": 0, "scanStandbyTime": 12.0}
        self.assertGreater(
            score_build(st_no_msl, w_en0, "pve_mission", mission=m10, use_mission_preset=False),
            score_build(st_no_msl_slow, w_en0, "pve_mission", mission=m10, use_mission_preset=False),
        )

    def test_optimizer_special_mission_selection(self) -> None:
        from backend.missions import get_mission
        from backend.optimizer import (
            _build_candidates,
            _matching_core_for_gen,
            _select_frame_inner_for_weapons,
            _weapon_profile,
            optimize_builds,
        )
        from backend.scoring import resolve_weights
        from backend.stats import CATALOG

        m43 = get_mission("ch5_breach_the_karman_line")
        m44 = get_mission("ch5_shut_down_the_closure_satellite")
        m10 = get_mission("ch1_investigate_baws_arsenal_no_2")

        res_m43 = optimize_builds(None, mission_id="ch5_breach_the_karman_line", preset_id="pve_auto", top_k=5)
        self.assertIsNone(res_m43["error"])
        self.assertGreaterEqual(len(res_m43["builds"]), 1)
        for b in res_m43["builds"]:
            self.assertNotIn("DF-ET-09 TAI-YANG-SHOU", b["build"].values())
            self.assertFalse(b["stats"]["enShortfall"])

        cands = _build_candidates(None, {}, set(), None, False)
        wp_en = _weapon_profile(("Vvc-760PR", "Vvc-760PR", "VP-60LCS", "VP-60LCS"))
        w_m43 = resolve_weights(m43["preset_base"], m43["weights"])
        sel_m43 = _select_frame_inner_for_weapons(cands, wp_en, "energy_spec", w_m43, mission=m43, use_mission_preset=True)
        self.assertIn("AG-J-098 JOSO", sel_m43["generator"])
        self.assertIn("VE-20B", sel_m43["generator"])
        self.assertIn("IA-C01B: GILLS", sel_m43["booster"])
        self.assertIn("BC-0200 GRIDWALKER", sel_m43["booster"])
        self.assertIn("IB-C03B: NGI 001", sel_m43["booster"])

        # _matching_core_for_gen ignores Coral SupplyAdj on infinite_en
        cores_sample = ["CS-5000 MAIN DISH", "DF-BD-08 TIAN-QIANG"]
        self.assertEqual(_matching_core_for_gen("IB-C03G: NGI 000", cores_sample, infinite_en=False), "CS-5000 MAIN DISH")
        self.assertEqual(_matching_core_for_gen("IB-C03G: NGI 000", cores_sample, infinite_en=True), "DF-BD-08 TIAN-QIANG")

        # stealth_enemies retains fast-scan heads
        wp_kin = _weapon_profile(("MA-J-200 RANSETSU-RF", "MA-J-200 RANSETSU-RF", "BML-G1/P20MLT-04", "BML-G1/P20MLT-04"))
        w_m10 = resolve_weights(m10["preset_base"], m10["weights"])
        sel_m10 = _select_frame_inner_for_weapons(cands, wp_kin, "mid_kinetic", w_m10, mission=m10, use_mission_preset=True)
        fast_heads = sorted(
            [h for h in cands["head"] if float(CATALOG.get("Head", h).get("ScanStandbyTime") or 0.0) > 0.0],
            key=lambda h: (float(CATALOG.get("Head", h)["ScanStandbyTime"]), -float(CATALOG.get("Head", h).get("ScanDistance") or 0.0)),
        )[:2]
        for fh in fast_heads:
            self.assertIn(fh, sel_m10["head"])

        # aerial mission (M44) retains top UpwardThrust boosters
        w_m44 = resolve_weights(m44["preset_base"], m44["weights"])
        sel_m44 = _select_frame_inner_for_weapons(cands, wp_kin, "mid_kinetic", w_m44, mission=m44, use_mission_preset=True)
        top_up = sorted(
            [b for b in cands["booster"] if b != "(NOTHING)"],
            key=lambda b: float(CATALOG.get("Booster", b).get("UpwardThrust") or 0.0),
            reverse=True,
        )[:2]
        for ub in top_up:
            self.assertIn(ub, sel_m44["booster"])

    def test_aerial_aoe_bonus_does_not_mask_short_non_tracking_penalty(self) -> None:
        from backend.missions import get_mission
        from backend.scoring import _unit_quick_score, resolve_weights, score_build
        from backend.stats import compute_ac_stats

        m40 = get_mission("ch5_take_the_uninhabited_floating_city")  # aerial + aoe_bonus=0.08
        w_m40 = resolve_weights(m40["preset_base"], m40["weights"])
        m40_ground = {**m40, "recommended_traits": ["stagger_punish", "burst_damage"], "enemies": {"tags": ["ac_duel"]}}
        for name, expected_pen in (("DF-ET-09 TAI-YANG-SHOU", -70.0), ("WB-0000 BAD COOK", -35.0)):
            q_aer = _unit_quick_score(name, w_m40, m40["preset_base"], "melee_rush", mission=m40, use_mission_preset=True)
            q_gnd = _unit_quick_score(name, w_m40, m40["preset_base"], "melee_rush", mission=m40_ground, use_mission_preset=True)
            self.assertLessEqual(q_aer - q_gnd, expected_pen)

        base = {
            "head": "HD-011 MELANDER",
            "core": "BD-011 MELANDER",
            "arms": "AR-011 MELANDER",
            "legs": "06-041 MIND ALPHA",
            "booster": "IB-C03B: NGI 001",
            "fcs": "FC-008 TALBOT",
            "generator": "VP-20D",
            "rightArm": "MA-J-200 RANSETSU-RF",
            "leftArm": "MA-J-200 RANSETSU-RF",
            "rightBack": None,
            "leftBack": None,
            "expansion": "PULSE ARMOR",
        }
        st0 = compute_ac_stats(base)
        st_cook_aer = {**st0, "aoeWeaponCount": 1, "shortNonTrackingCount": 1, "manualShortAoeCount": 0}
        st_tai_aer = {**st0, "aoeWeaponCount": 1, "shortNonTrackingCount": 1, "manualShortAoeCount": 1}
        self.assertLess(
            score_build(st_cook_aer, w_m40, m40["preset_base"], "melee_rush", mission=m40, use_mission_preset=True),
            score_build(st0, w_m40, m40["preset_base"], "melee_rush", mission=m40, use_mission_preset=True),
        )
        self.assertLess(
            score_build(st_tai_aer, w_m40, m40["preset_base"], "melee_rush", mission=m40, use_mission_preset=True),
            score_build(st0, w_m40, m40["preset_base"], "melee_rush", mission=m40, use_mission_preset=True),
        )

    def test_aerial_boss_slow_proj_blast_fcs_and_low_ammo(self) -> None:
        from backend.missions import get_mission
        from backend.optimizer import _select_frame_inner_for_weapons, _weapon_profile
        from backend.scoring import _unit_quick_score, resolve_weights, score_build
        from backend.stats import CATALOG, _fcs_range_warning, analyze_build, compute_ac_stats

        ayre = get_mission("ch5_shut_down_the_closure_satellite")
        w_ayre = resolve_weights(ayre["preset_base"])
        ground = {
            **ayre,
            "recommended_traits": ["stagger_punish", "stability"],
            "enemies": {"tags": ["ac_duel"]},
            "score_profile": {**ayre["score_profile"], "ammo_importance": "medium"},
        }

        base_morley = {
            "rightArm": "44-141 JVLN ALPHA", "leftArm": "44-141 JVLN ALPHA",
            "rightBack": "SB-033M MORLEY", "leftBack": "SB-033M MORLEY",
            "head": "HD-033M VERRILL", "core": "VE-40A",
            "arms": "AR-012 MELANDER C3", "legs": "LG-022T BORNEMISSZA",
            "fcs": "FCS-G2/P05", "generator": "VP-20D",
            "booster": None, "expansion": "ASSAULT ARMOR",
        }
        base_earshot_p05 = {**base_morley, "rightBack": "EARSHOT", "leftBack": "EARSHOT"}
        base_earshot_talbot = {**base_earshot_p05, "fcs": "FC-008 TALBOT"}
        base_morley_talbot = {**base_morley, "fcs": "FC-008 TALBOT"}

        st_mp = compute_ac_stats(base_morley)
        st_mt = compute_ac_stats(base_morley_talbot)
        st_ep = compute_ac_stats(base_earshot_p05)
        st_et = compute_ac_stats(base_earshot_talbot)

        # Derived fields exist and match weapon/FCS stats
        self.assertEqual(st_mp["slowProjCount"], 2)
        self.assertEqual(st_mp["largeBlastCount"], 0)
        self.assertEqual(st_mp["closeAssist"], 42)
        self.assertEqual(st_et["slowProjCount"], 0)
        self.assertEqual(st_et["largeBlastCount"], 2)
        self.assertEqual(st_et["closeAssist"], 65)

        # Mixed close+mid FCS warning catches P05 (Close 42) when close weapons >= 35%
        self.assertTrue(st_mp["fcsRangeWarning"])
        self.assertIsNone(st_mt["fcsRangeWarning"])
        self.assertIsNone(_fcs_range_warning(CATALOG.get("FCS", "FC-008 TALBOT"), [CATALOG.get("Unit", "44-141 JVLN ALPHA"), CATALOG.get("Unit", "SB-033M MORLEY")]))

        # Ayre diagnostics: warn slow projectile on aerial_boss; suppress low-ammo tip when ammo_importance=low
        an_mp = analyze_build(base_morley, st_mp, mission=ayre)
        self.assertTrue(any("BulletSpeed ≤1200" in it["text"] for it in an_mp["issues"]))
        an_et = analyze_build(base_earshot_talbot, st_et, mission=ayre)
        self.assertFalse(any("Multiple low-ammo" in it["text"] for it in an_et["issues"]))
        an_et_no_mission = analyze_build(base_earshot_talbot, st_et, mission=None)
        self.assertTrue(any("Multiple low-ammo" in it["text"] for it in an_et_no_mission["issues"]))

        # Beam quick score prefers EARSHOT over MORLEY on Ayre, while keeping MORLEY ahead on ground duels
        q_ear_ayre = _unit_quick_score("EARSHOT", w_ayre, ayre["preset_base"], "tank_juggernaut", ayre, True)
        q_mor_ayre = _unit_quick_score("SB-033M MORLEY", w_ayre, ayre["preset_base"], "tank_juggernaut", ayre, True)
        self.assertGreater(q_ear_ayre, q_mor_ayre)
        q_ear_gnd = _unit_quick_score("EARSHOT", w_ayre, ground["preset_base"], "tank_juggernaut", ground, True)
        q_mor_gnd = _unit_quick_score("SB-033M MORLEY", w_ayre, ground["preset_base"], "tank_juggernaut", ground, True)
        self.assertGreater(q_mor_gnd, q_ear_gnd)

        # Composite score on Ayre prefers EARSHOT+TALBOT over MORLEY+P05 and TALBOT over P05 on slow tank
        sc_mp = score_build(st_mp, w_ayre, ayre["preset_base"], "tank_juggernaut", ayre, True)
        sc_ep = score_build(st_ep, w_ayre, ayre["preset_base"], "tank_juggernaut", ayre, True)
        sc_et = score_build(st_et, w_ayre, ayre["preset_base"], "tank_juggernaut", ayre, True)
        self.assertGreater(sc_et, sc_mp)
        self.assertGreater(sc_et, sc_ep)

        # FCS candidate selection retains TALBOT for slow tank vs aerial boss even with all endgame FCS owned
        cands = {
            slot: [p["Name"] for p in CATALOG.by_kind[kind]]
            for slot, kind in (
                ("head", "Head"), ("core", "Core"), ("arms", "Arms"), ("legs", "Legs"),
                ("fcs", "FCS"), ("generator", "Generator"), ("booster", "Booster"),
            )
        }
        wp = _weapon_profile(("44-141 JVLN ALPHA", "44-141 JVLN ALPHA", "EARSHOT", "EARSHOT"))
        sel = _select_frame_inner_for_weapons(cands, wp, "tank_juggernaut", w_ayre, mission=ayre, use_mission_preset=True)
        self.assertIn("FC-008 TALBOT", sel["fcs"])

    def test_missions_ng_cycle_chapter_order_and_branch_groups(self) -> None:
        from backend.missions import MISSIONS_LIST, get_mission, validate_missions_catalog
        from backend.save_parser import infer_mission_progress

        self.assertEqual(validate_missions_catalog(), [])
        self.assertEqual(len(MISSIONS_LIST), 59)
        self.assertEqual([m["order"] for m in MISSIONS_LIST], list(range(1, 60)))

        # Three newly added NG++ missions from MissionParam.param
        insp = get_mission("ch1_obstruct_the_mandatory_inspection")
        self.assertEqual((insp["chapter"], insp["ng_cycle"], insp["save_mission_ids"], insp["base_reward"]), (1, "NG++", [2200], 550000))
        wp_alt = get_mission("ch1_attack_the_watchpoint_alt")
        self.assertEqual((wp_alt["chapter"], wp_alt["ng_cycle"], wp_alt["save_mission_ids"], wp_alt["base_reward"]), (1, "NG++", [2055], 380000))
        self.assertTrue(wp_alt.get("stealth_enemies"))
        sc_alt = get_mission("ch3_survey_the_uninhabited_floating_city_alt")
        self.assertEqual((sc_alt["chapter"], sc_alt["ng_cycle"], sc_alt["save_mission_ids"], sc_alt["base_reward"]), (3, "NG++", [5105], 380000))

        pr = get_mission("ch3_prisoner_rescue")
        self.assertEqual(pr["chapter"], 1)
        self.assertEqual(pr["ng_cycle"], "NG+")
        self.assertEqual(pr["code"], "M09-NG1")
        self.assertNotIn("G6 Red", pr["enemies"]["summary"])
        self.assertNotIn("Tank", pr["enemies"]["summary"])
        self.assertNotIn("Tank", pr["boss"]["notes"])

        sb = get_mission("ch3_stop_the_secret_data_breach")
        self.assertEqual(sb["chapter"], 2)
        self.assertEqual(sb["ng_cycle"], "NG+")
        self.assertEqual(sb["code"], "M13-ALT")
        self.assertTrue(sb.get("stealth_enemies"))
        self.assertIn("Grid 086", sb["terrain"]["summary"])
        self.assertIn("5 hacking drones", sb["enemies"]["summary"])

        d2a = get_mission("ch4_underground_exploration_depth_2_alt")
        self.assertEqual(d2a["chapter"], 4)
        self.assertEqual(d2a["ng_cycle"], "NG+")
        self.assertIn("Fortaleza", d2a["boss"]["notes"])

        # Chapter 3 decision pairs remain separated properly
        self.assertEqual(get_mission("ch3_tunnel_sabotage")["branch_group"], "ch3_decision_tunnel")
        self.assertEqual(get_mission("ch3_prevent_corporate_salvage_of_new_tech")["branch_group"], "ch3_decision_tunnel")
        self.assertEqual(get_mission("ch3_eliminate_the_enforcement_squads")["branch_group"], "ch3_decision_1")
        self.assertEqual(get_mission("ch3_destroy_the_special_forces_craft")["branch_group"], "ch3_decision_1")

        # Regain Control of the Xylem does not list Carla as an active boss fight or tag ac_duel
        rx = get_mission("ch5_regain_control_of_the_xylem")
        self.assertNotIn("CARLA", rx["boss"]["name"].upper())
        self.assertNotIn("ac_duel", rx["enemies"]["tags"])

        # Prisoner Rescue open flag on an early NG+ save must infer Chapter 1, not Chapter 3
        mp = infer_mission_progress({2140: 1}, {}, {"legs": ["2C-2000 CRAWLER"]})
        self.assertEqual(mp["inferred_chapter"], 1)
        self.assertEqual(mp["recommended_mission_id"], "ch3_prisoner_rescue")

    def test_branch_group_candidates_filtered_by_cycle(self) -> None:
        from backend.missions import get_mission
        from backend.save_parser import infer_mission_progress

        # All 8 exclusiveGroup pairs in MissionParam.param have matching branch_group tags
        expected_groups = {
            "ch1_decision_1": ("ch1_destroy_the_weaponized_mining_ship", "ch1_escort_the_weaponized_mining_ship"),
            "ch2_decision_1": ("ch2_eliminate_the_doser_faction", "ch3_stop_the_secret_data_breach"),
            "ch3_decision_tunnel": ("ch3_tunnel_sabotage", "ch3_prevent_corporate_salvage_of_new_tech"),
            "ch3_decision_export": ("ch3_historic_data_recovery", "ch3_coral_export_denial"),
            "ch3_decision_1": ("ch3_eliminate_the_enforcement_squads", "ch3_destroy_the_special_forces_craft"),
            "ch3_decision_dam": ("ch3_defend_the_old_spaceport", "ch3_defend_the_dam_complex"),
            "ch4_decision_1": ("ch4_intercept_the_redguns", "ch4_ambush_the_vespers", "ch4_eliminate_viii"),
            "ch5_ending_split": ("ch5_intercept_the_corporate_forces", "ch5_eliminate_cinder_carla"),
        }
        for bg, mids in expected_groups.items():
            for mid in mids:
                self.assertEqual(get_mission(mid)["branch_group"], bg)

        empty_inv = {"legs": ["2C-2000 CRAWLER"]}

        # NG save: never surface [NG+] or [NG++] branch siblings
        mp_ng_m07 = infer_mission_progress({2080: 0}, {}, empty_inv)
        self.assertNotIn("ch1_escort_the_weaponized_mining_ship", mp_ng_m07["candidate_mission_ids"])
        mp_ng_m13 = infer_mission_progress({7960: 0}, {}, empty_inv)
        self.assertNotIn("ch3_stop_the_secret_data_breach", mp_ng_m13["candidate_mission_ids"])
        mp_ng_m18 = infer_mission_progress({3420: 0}, {}, empty_inv)
        self.assertNotIn("ch3_prevent_corporate_salvage_of_new_tech", mp_ng_m18["candidate_mission_ids"])
        mp_ng_m27 = infer_mission_progress({7950: 0}, {}, empty_inv)
        self.assertNotIn("ch3_defend_the_dam_complex", mp_ng_m27["candidate_mission_ids"])
        mp_ng_m28 = infer_mission_progress({3500: 0}, {}, empty_inv)
        self.assertNotIn("ch3_coral_export_denial", mp_ng_m28["candidate_mission_ids"])
        mp_ng_m34 = infer_mission_progress({7930: 0}, {}, empty_inv)
        self.assertIn("ch4_ambush_the_vespers", mp_ng_m34["candidate_mission_ids"])
        self.assertNotIn("ch4_eliminate_viii", mp_ng_m34["candidate_mission_ids"])

        # NG+ save (one Ch.5 ending cleared): show NG+ siblings, still hide NG++
        mp_ngp_m13 = infer_mission_progress({6000: 0x13, 7960: 0}, {}, empty_inv)
        self.assertIn("ch3_stop_the_secret_data_breach", mp_ngp_m13["candidate_mission_ids"])
        mp_ngp_m18 = infer_mission_progress({6000: 0x13, 3420: 0}, {}, empty_inv)
        self.assertIn("ch3_prevent_corporate_salvage_of_new_tech", mp_ngp_m18["candidate_mission_ids"])
        mp_ngp_m27 = infer_mission_progress({6000: 0x13, 7950: 0}, {}, empty_inv)
        self.assertIn("ch3_defend_the_dam_complex", mp_ngp_m27["candidate_mission_ids"])
        mp_ngp_m07 = infer_mission_progress({6000: 0x13, 2080: 0}, {}, empty_inv)
        self.assertNotIn("ch1_escort_the_weaponized_mining_ship", mp_ngp_m07["candidate_mission_ids"])
        mp_ngp_m28 = infer_mission_progress({6000: 0x13, 3500: 0}, {}, empty_inv)
        self.assertNotIn("ch3_coral_export_denial", mp_ngp_m28["candidate_mission_ids"])
        mp_ngp_m34 = infer_mission_progress({6000: 0x13, 7930: 0}, {}, empty_inv)
        self.assertNotIn("ch4_eliminate_viii", mp_ngp_m34["candidate_mission_ids"])

        # NG++ save (both Ch.5 endings cleared): show NG++ siblings too
        mp_ngpp_m07 = infer_mission_progress({6000: 0x13, 6010: 0x13, 2080: 0}, {}, empty_inv)
        self.assertIn("ch1_escort_the_weaponized_mining_ship", mp_ngpp_m07["candidate_mission_ids"])
        mp_ngpp_m28 = infer_mission_progress({6000: 0x13, 6010: 0x13, 3500: 0}, {}, empty_inv)
        self.assertIn("ch3_coral_export_denial", mp_ngpp_m28["candidate_mission_ids"])
        mp_ngpp_m34 = infer_mission_progress({6000: 0x13, 6010: 0x13, 7930: 0}, {}, empty_inv)
        self.assertIn("ch4_eliminate_viii", mp_ngpp_m34["candidate_mission_ids"])

        # Tier 2 inventory-inferred Ch.4 save (no flags) hides NG++ sibling
        ch4_inv = {k: list(v) for k, v in DEMO_PRESETS["midgame"]["owned"].items()}
        ch4_inv["legs"].extend([f"FAKE_PAD_{i}" for i in range(60)])
        mp_inv_ch4 = infer_mission_progress({}, {}, ch4_inv)
        self.assertEqual(mp_inv_ch4["detection_mode"], "inventory_inferred")
        self.assertIn("ch4_ambush_the_vespers", mp_inv_ch4["candidate_mission_ids"])
        self.assertNotIn("ch4_eliminate_viii", mp_inv_ch4["candidate_mission_ids"])

    def test_red_comet_pr1_pr2_diagnostics_and_srank_budget(self) -> None:
        from backend.arena import get_arena
        from backend.missions import get_mission, summarize_mission
        from backend.stats import DEFAULT_OS_TUNING

        # 1. Vertical missile warning scoped to tight_corridor / mission=None (not open_sky or Arena)
        vtc_build = {
            "rightArm": "DF-BA-06 XUAN-GE",
            "leftArm": "HI-32: BU-TT/A",
            "rightBack": "BML-G1/P03VTC-08",
            "leftBack": "BML-G1/P03VTC-08",
            "head": "HD-012 MELANDER C3",
            "core": "CC-2000 ORBITER",
            "arms": "VP-46S",
            "legs": "2C-2000 CRAWLER",
            "booster": "BST-G2/P04",
            "fcs": "FCS-G2/P10SLT",
            "generator": "AG-J-098 JOSO",
            "expansion": "PULSE ARMOR",
        }
        vtc_st = compute_ac_stats(vtc_build)
        m08_issues = analyze_build(vtc_build, vtc_st, mission=get_mission("ch1_operation_wallclimber"))["issues"]
        m45_issues = analyze_build(vtc_build, vtc_st, mission=get_mission("ch5_destroy_the_drive_block"))["issues"]
        ar_issues = analyze_build(vtc_build, vtc_st, mission=get_arena("arena_126"))["issues"]
        m12_issues = analyze_build(vtc_build, vtc_st, mission=get_mission("ch2_infiltrate_grid_086"))["issues"]
        none_issues = analyze_build(vtc_build, vtc_st, mission=None)["issues"]
        self.assertFalse(any("Vertical Missiles" in i["text"] for i in m08_issues))
        self.assertFalse(any("Vertical Missiles" in i["text"] for i in m45_issues))
        self.assertFalse(any("Vertical Missiles" in i["text"] for i in ar_issues))
        self.assertTrue(any(i["severity"] == "warn" and "Vertical Missiles" in i["text"] for i in m12_issues))
        self.assertTrue(any(i["severity"] == "tip" and "Vertical Missiles" in i["text"] for i in none_issues))

        # 2. Overburdened with Weight Control OS Tuning still invalid, emits helpful note
        ob_build = {
            "rightArm": "MAJESTIC",
            "leftArm": "PB-033M ASHMEAD",
            "rightBack": "VE-60LCB",
            "leftBack": "VE-60LCB",
            "head": "KASUAR/44Z",
            "core": "LAMMERGEIER/40F",
            "arms": "AA-J-123 BASHO",
            "legs": "LG-011 MELANDER",
            "booster": "AB-J-137 KIKAKU",
            "fcs": "FC-008 TALBOT",
            "generator": "VE-20C",
            "expansion": "PULSE ARMOR",
        }
        ob_st = compute_ac_stats(ob_build)
        self.assertFalse(ob_st["valid"])
        ob_wc = analyze_build(ob_build, ob_st, os_tuning={**DEFAULT_OS_TUNING, "weight_control": True})["issues"]
        ob_no = analyze_build(ob_build, ob_st, os_tuning={**DEFAULT_OS_TUNING, "weight_control": False})["issues"]
        self.assertTrue(any("Weight Control" in i["text"] for i in ob_wc))
        self.assertFalse(any("Weight Control" in i["text"] for i in ob_no))
        self.assertTrue(any("outside Stagger punish windows" in i["text"] for i in ob_no))

        # 3. Bare-Hand Punch tip + Pulse Armor opening strength on Arena/boss
        bh_build = {
            "rightArm": "(NOTHING)",
            "leftArm": "HI-32: BU-TT/A",
            "rightBack": "DF-BA-06 XUAN-GE",
            "leftBack": "DF-BA-06 XUAN-GE",
            "head": "DF-HD-08 TIAN-QIANG",
            "core": "NACHTREIHER/40E",
            "arms": "VP-46S",
            "legs": "NACHTREIHER/42E",
            "booster": "ALULA/21E",
            "fcs": "FCS-G2/P05",
            "generator": "DF-GN-06 MING-TANG",
            "expansion": "PULSE ARMOR",
        }
        bh_diag = analyze_build(bh_build, compute_ac_stats(bh_build), mission=get_arena("arena_128"))
        self.assertTrue(any("Bare-Hand Punch" in i["text"] for i in bh_diag["issues"]))
        self.assertTrue(any("opening salvos" in s for s in bh_diag["strengths"]))

        # 4. Smart ammo warning & summarize_mission S-Rank fields
        m07_sum = summarize_mission(get_mission("ch1_escort_the_weaponized_mining_ship"))
        self.assertIn("bullet_cost_rate", m07_sum)
        self.assertIn("repair_cost_coef", m07_sum)
        fake_st_130k = {**vtc_st, "totalAmmoCost": 130400}
        m07_iss = analyze_build(vtc_build, fake_st_130k, mission=get_mission("ch1_escort_the_weaponized_mining_ship"))["issues"]
        m21_iss = analyze_build(vtc_build, {**vtc_st, "totalAmmoCost": 100000}, mission=get_mission("ch3_eliminate_the_enforcement_squads"))["issues"]
        m39_iss = analyze_build(vtc_build, {**vtc_st, "totalAmmoCost": 200000}, mission=get_mission("ch5_escape"))["issues"]
        m29_iss = analyze_build(vtc_build, {**vtc_st, "totalAmmoCost": 160800}, mission=get_mission("ch3_coral_export_denial"))["issues"]
        self.assertFalse(any("High ammo reserve" in i["text"] for i in m07_iss))
        self.assertFalse(any("High ammo reserve" in i["text"] for i in m39_iss))
        self.assertTrue(any("High ammo reserve" in i["text"] for i in m21_iss))
        self.assertTrue(any("High ammo reserve" in i["text"] for i in m29_iss))

        # 5. M29 Coral Export Denial prioritizes missile_kite at #1
        m29_res = optimize_builds(
            DEMO_PRESETS["full"]["owned"],
            mission_id="ch3_coral_export_denial",
            preset_id="pve_auto",
            use_mission_preset=True,
            top_k=3,
        )
        self.assertEqual(m29_res["builds"][0]["archetype"], "missile_kite")

    def test_booster_retention_explanations_and_mission_guides(self) -> None:
        from backend.arena import get_arena
        from backend.missions import MISSIONS_LIST, get_mission, summarize_mission
        from backend.optimizer import _select_frame_inner_for_weapons, _weapon_profile
        from backend.scoring import _explain_build, resolve_weights

        # 2.1: ABThrust booster (BUERZEL/21D) retained on long/pve_boss; KIKAKU retained for lunging melee
        cands = {
            "legs": ["EL-TL-10 FIRMEZA"],
            "arms": ["AA-J-123 BASHO"],
            "fcs": ["FC-008 TALBOT"],
            "generator": ["DF-GN-08 SAN-TAI"],
            "core": ["NACHTREIHER/40E"],
            "head": ["KASUAR/44Z"],
            "booster": [
                "ALULA/21E", "FLUEGEL/21Z", "IB-C03B: NGI 001", "IA-C01B: GILLS",
                "BST-G2/P04", "BST-G2/P06SPD", "BUERZEL/21D", "AB-J-137 KIKAKU", "BC-0600 12345",
            ],
        }
        m12 = get_mission("ch2_infiltrate_grid_086")
        wp_melee = _weapon_profile(("MAJESTIC", "PB-033M ASHMEAD", "VP-60LCD", "VP-60LCD"))
        w = resolve_weights(m12["preset_base"], m12["weights"])
        picked = _select_frame_inner_for_weapons(cands, wp_melee, "energy_spec", w, mission=m12, use_mission_preset=True)
        self.assertIn("BUERZEL/21D", picked["booster"])
        self.assertIn("AB-J-137 KIKAKU", picked["booster"])

        # 2.2: _explain_build includes booster role and expansion opening hint
        b_buerzel = {
            "rightArm": "DF-GR-07 GOU-CHEN",
            "leftArm": "PB-033M ASHMEAD",
            "rightBack": "SONGBIRDS",
            "leftBack": "SONGBIRDS",
            "head": "DF-HD-08 TIAN-QIANG",
            "core": "NACHTREIHER/40E",
            "arms": "VP-46S",
            "legs": "VP-424",
            "booster": "BUERZEL/21D",
            "fcs": "FC-008 TALBOT",
            "generator": "VP-20D",
            "expansion": "PULSE ARMOR",
        }
        reasons_b = _explain_build(b_buerzel, compute_ac_stats(b_buerzel), "pve_mission", None, None, m12)
        self.assertTrue(any("AB speed" in r for r in reasons_b))
        reasons_pa = _explain_build(b_buerzel, compute_ac_stats(b_buerzel), "pve_boss", None, None, get_arena("arena_126"))
        self.assertTrue(any("PULSE ARMOR blocks opening salvos" in r for r in reasons_pa))

        b_aa = {**b_buerzel, "booster": "AB-J-137 KIKAKU", "arms": "AA-J-123 BASHO", "expansion": "ASSAULT ARMOR"}
        reasons_aa = _explain_build(b_aa, compute_ac_stats(b_aa), "pve_boss", None, None, get_arena("arena_128"))
        self.assertTrue(any("No-Damage/S-Rank" in r for r in reasons_aa))
        b_aa_nom = {**b_aa, "arms": "AR-011 MELANDER"}
        reasons_kik = _explain_build(b_aa_nom, compute_ac_stats(b_aa_nom), "pve_boss", None, None, get_arena("arena_128"))
        self.assertTrue(any("melee lunge" in r for r in reasons_kik))

        # 2.3: All 59 missions have valid YouTube walkthrough_url + boolean log flags
        import re
        self.assertEqual(len(MISSIONS_LIST), 59)
        for m in MISSIONS_LIST:
            sm = summarize_mission(m)
            self.assertRegex(sm["walkthrough_url"], r"^https://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]+$")
            self.assertIsInstance(sm["has_combat_logs"], bool)
            self.assertIsInstance(sm["has_data_logs"], bool)
            for hp in sm["hidden_parts"]:
                self.assertIsInstance(hp.get("video_sec"), int)
                self.assertGreaterEqual(hp["video_sec"], 0)
        from backend.arena import ARENA_LIST, summarize_arena
        self.assertEqual(len(ARENA_LIST), 41)
        for a in ARENA_LIST:
            sa = summarize_arena(a)
            self.assertRegex(sa["walkthrough_url"], r"^https://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]+(&t=\d+s)?$")

    def test_audit_expansion_sync_fast_score_and_excluded_req(self) -> None:
        import hashlib
        import struct
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from backend.save_parser import CHECKSUM_TAIL, SL2_AES_KEY
        from backend.scoring import resolve_weights, score_build, score_build_breakdown
        from backend.stats import is_aerial_mission
        from backend.missions import get_mission

        # 1. parse_save_bytes seeds owned["expansion"] from OsReinforce for direct API callers
        def sec(name: str, payload: bytes) -> bytes:
            return name.encode("ascii").ljust(16, b"\x00") + struct.pack("<IIII", len(payload), 0, 0, 0) + payload

        eq = bytearray(0x2A0)
        struct.pack_into("<IIII", eq, 0x290, 0x08000001, 10010100, 1, 1)
        os_vals = [0] * 20
        os_vals[12] = 1  # ASSAULT ARMOR
        os_vals[13] = 2  # PULSE ARMOR
        gdm = sec("EquipData", bytes(eq)) + sec("OsReinforce", struct.pack("<20I", *os_vals))
        pt = bytearray(b"\x00\x00\x00\x00" + sec("GameDataMan", gdm))
        pt.extend(b"\x00" * ((-len(pt) - CHECKSUM_TAIL) % 16))
        pt.extend(hashlib.md5(pt[4:]).digest() + b"\x00" * 0x0C)
        iv = b"\x05" * 16
        enc = Cipher(algorithms.AES(SL2_AES_KEY), modes.CBC(iv)).encryptor()
        blob = iv + enc.update(bytes(pt)) + enc.finalize()
        hdr = bytearray(0x60)
        hdr[:4] = b"BND4"
        struct.pack_into("<i", hdr, 0x0C, 1)
        struct.pack_into("<qI", hdr, 0x48, len(blob), 0x60)
        parsed = parse_save_bytes(bytes(hdr) + blob, source_label="exp_owned.sl2")
        self.assertEqual(parsed["owned"]["expansion"], ["ASSAULT ARMOR", "PULSE ARMOR"])
        self.assertEqual(parsed["owned_counts"]["expansion"], 2)
        self.assertEqual(parsed["unique_parts_count"], 3)

        # 2. Fast-path score_build matches breakdown total; set-free is_aerial_mission handles missing keys
        st = compute_ac_stats(DEMO_PRESETS["full"]["equipped"])
        w = resolve_weights("pve_boss")
        m_worm = get_mission("ch3_destroy_the_ice_worm")
        sc = score_build(st, w, "pve_boss", "melee_rush", mission=m_worm)
        bd = score_build_breakdown(st, w, "pve_boss", "melee_rush", mission=m_worm)
        self.assertEqual(sc, bd["total"])
        self.assertFalse(is_aerial_mission(None))
        self.assertFalse(is_aerial_mission({}))
        self.assertTrue(is_aerial_mission({"recommended_traits": ["aerial_mobility"]}))
        self.assertTrue(is_aerial_mission({"enemies": {"tags": ["aerial_boss"]}}))

        # 3. compute_shop_upgrades handles excluded required mission weapon cleanly
        up = compute_shop_upgrades(
            DEMO_PRESETS["chapter1"]["owned"],
            mission_id="ch3_destroy_the_ice_worm",
            excluded=["VE-60SNA"],
            current_build=DEMO_PRESETS["chapter1"]["equipped"],
        )
        self.assertIsNone(up["error"])
        self.assertTrue(any("VE-60SNA" in msg for msg in up["mission_warnings"]))

    def test_pass1_adversarial_audit_fixes(self) -> None:
        import hashlib
        import struct
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from backend.core_api import run_optimize_payload, run_upgrades_payload
        from backend.optimizer import _build_diff_count
        from backend.save_parser import CHECKSUM_TAIL, EQ_INVENTORY_MAX_SLOTS, EQ_INVENTORY_OFFSET, SL2_AES_KEY, parse_decrypted_user_data0
        from backend.scoring import score_build_breakdown
        from backend.stats import classify_archetype

        # 1. primaryRangeBand and _fcs_range_warning both respect Weapon Bay duty-cycle scaling (bay_mult)
        bay_build = {
            "rightArm": "SG-027 ZIMMERMAN",
            "leftArm": "HML-G2/P19MLT-04",
            "rightBack": "LR-037 HARRIS",
            "leftBack": "BML-G2/P05MLT-10",
            "head": "HD-011 MELANDER",
            "core": "BD-011 MELANDER",
            "arms": "AR-011 MELANDER",
            "legs": "LG-011 MELANDER",
            "booster": "BST-G2/P04",
            "fcs": "FCS-G2/P10SLT",
            "generator": "VP-20D",
            "expansion": "PULSE ARMOR",
        }
        st_bay = compute_ac_stats(bay_build, {"weapon_bay": True}, swap_style="casual")
        self.assertEqual(st_bay["primaryRangeBand"], "missile")
        self.assertEqual(classify_archetype(st_bay), "missile_kite")

        pair_only = {**bay_build, "leftArm": "(NOTHING)", "leftBack": "(NOTHING)", "fcs": "FCS-G2/P05"}
        st_pair = compute_ac_stats(pair_only, {"weapon_bay": True}, swap_style="casual")
        self.assertIsNone(st_pair["fcsRangeWarning"])
        an_pair = analyze_build(pair_only, st_pair, {"weapon_bay": True}, owned_fcs={"FCS-G2/P05"})
        self.assertFalse(any("close-range (<130m)" in it["text"] for it in an_pair["issues"]))

        # 2. owns_all_catalog dream_build recomputes analysis/reasons after picking expansion
        full_no_exp = {**DEMO_PRESETS["full"]["owned"], "expansion": []}
        up_sh = compute_shop_upgrades(full_no_exp, preset_id="pve_tank", locked={"leftBack": "VP-61PS"})
        db = up_sh["dream_build"]
        self.assertIsNotNone(db)
        self.assertEqual(db["build"]["expansion"], "TERMINAL ARMOR")
        self.assertTrue(any("do NOT stack" in it["text"] for it in db["analysis"]["issues"]))

        # 3. infinite_en mission with EN-only custom_weights falls back to non-EN categories (not weighted_raw=0)
        from backend.missions import get_mission
        st_full = compute_ac_stats(DEMO_PRESETS["full"]["equipped"])
        bd_inf = score_build_breakdown(
            st_full,
            {"ap": 0.0, "stability": 0.0, "speed": 0.0, "en": 100.0, "stagger": 0.0, "damage": 0.0},
            "pve_boss",
            mission=get_mission("ch5_breach_the_karman_line"),
        )
        self.assertGreater(bd_inf["weighted_raw"], 10.0)
        self.assertEqual(bd_inf["weights"]["en"], 0.0)

        # 4. _build_diff_count normalizes None vs "(NOTHING)"
        a_none = {**bay_build, "rightBack": None, "leftBack": None}
        b_noth = {**bay_build, "rightBack": "(NOTHING)", "leftBack": "(NOTHING)"}
        self.assertEqual(_build_diff_count(a_none, b_noth), 0)

        # 5. core_api rejects unhashable swap_style/sort_by and non-dict owned cleanly with ValueError
        with self.assertRaises(ValueError):
            run_optimize_payload({"swap_style": []})
        with self.assertRaises(ValueError):
            run_optimize_payload({"owned": ["bad"]})
        with self.assertRaises(ValueError):
            run_upgrades_payload({"owned": {}, "sort_by": []})

        # 6. save_parser detects occupied slot past 1024 even with a hole before 1024, and parse_decrypted_user_data0 matches
        def sec(name: str, payload: bytes) -> bytes:
            return name.encode("ascii").ljust(16, b"\x00") + struct.pack("<IIII", len(payload), 0, 0, 0) + payload

        eq = bytearray(EQ_INVENTORY_OFFSET + (EQ_INVENTORY_MAX_SLOTS + 1) * 16)
        for i in range(EQ_INVENTORY_MAX_SLOTS):
            if i == 0:
                struct.pack_into("<IIII", eq, EQ_INVENTORY_OFFSET + i * 16, 0xFFFFFFFF, 0xFFFFFFFF, 0, 0)
            else:
                struct.pack_into("<IIII", eq, EQ_INVENTORY_OFFSET + i * 16, 0x08000001, 10010100, 1, i)
        struct.pack_into("<IIII", eq, EQ_INVENTORY_OFFSET + EQ_INVENTORY_MAX_SLOTS * 16, 0x18000002, 0x10000000 | 50000000, 1, 9999)
        pt = bytearray(b"\x00\x00\x00\x00" + sec("GameDataMan", sec("EquipData", bytes(eq))))
        pt.extend(b"\x00" * ((-len(pt) - CHECKSUM_TAIL) % 16))
        pt.extend(hashlib.md5(pt[4:]).digest() + b"\x00" * 0x0C)
        parsed_pt = parse_decrypted_user_data0(bytes(pt), source_label="hole_trunc.sl2")
        self.assertTrue(parsed_pt["md5_ok"])
        self.assertTrue(any("1024-slot" in w for w in parsed_pt["warnings"]))
        self.assertNotIn("HD-011 MELANDER", parsed_pt["owned"]["head"])

        iv = b"\x07" * 16
        enc = Cipher(algorithms.AES(SL2_AES_KEY), modes.CBC(iv)).encryptor()
        blob = iv + enc.update(bytes(pt)) + enc.finalize()
        hdr = bytearray(0x60)
        hdr[:4] = b"BND4"
        struct.pack_into("<i", hdr, 0x0C, 1)
        struct.pack_into("<qI", hdr, 0x48, len(blob), 0x60)
        parsed_full = parse_save_bytes(bytes(hdr) + blob, source_label="hole_trunc.sl2")
        self.assertEqual(parsed_pt["warnings"], parsed_full["warnings"])
        self.assertEqual(parsed_pt["owned"], parsed_full["owned"])

    def test_pass2_audit_fixes(self) -> None:
        from backend.optimizer import _build_candidates
        from backend.scoring import resolve_weights, score_build
        from backend.stats import classify_archetype

        # 1. owned_swaps replaces stale Tank booster with locked/owned booster when swapping to non-Tank legs
        cur_tank = {
            "rightArm": "RF-024 TURNER",
            "leftArm": "HI-32: BU-TT/A",
            "rightBack": "BML-G1/P20MLT-04",
            "leftBack": "BML-G1/P31DUO-02",
            "head": "HD-011 MELANDER",
            "core": "BD-011 MELANDER",
            "arms": "AR-011 MELANDER",
            "legs": "LG-022T BORNEMISSZA",
            "booster": "BST-G1/P10",  # stale ignored booster on Tank
            "fcs": "FCS-G2/P05",
            "generator": "VP-20C",
            "expansion": "PULSE ARMOR",
        }
        owned_sw = {
            **{k: [v] for k, v in cur_tank.items()},
            "legs": ["LG-022T BORNEMISSZA", "VP-422"],
            "booster": ["ALULA/21E"],
        }
        expected_st = compute_ac_stats({**cur_tank, "legs": "VP-422", "booster": "ALULA/21E"})
        expected_sc = round(score_build(expected_st, resolve_weights("pve_boss"), "pve_boss", classify_archetype(expected_st)), 2)

        up_excl = compute_shop_upgrades(owned_sw, preset_id="pve_boss", excluded=["BST-G1/P10"], current_build=cur_tank)
        vp_sw = next((s for s in up_excl["owned_swaps"] if s["slot"] == "legs" and s["to_part"] == "VP-422"), None)
        self.assertIsNotNone(vp_sw)
        self.assertEqual(vp_sw["score"], expected_sc)

        up_lock = compute_shop_upgrades(owned_sw, preset_id="pve_boss", locked={"booster": "ALULA/21E"}, current_build=cur_tank)
        vp_lock_sw = next((s for s in up_lock["owned_swaps"] if s["slot"] == "legs" and s["to_part"] == "VP-422"), None)
        self.assertIsNotNone(vp_lock_sw)
        self.assertEqual(vp_lock_sw["score"], expected_sc)

        up_none = compute_shop_upgrades(owned_sw, preset_id="pve_boss", excluded=["BST-G1/P10"], current_build={**cur_tank, "booster": None})
        self.assertEqual(up_excl["owned_swaps"], up_none["owned_swaps"])

        # 2. _build_candidates treats locked[slot]=None as unlocked for Weapon Bay (NOTHING) fallback
        cands = _build_candidates(
            {"rightArm": ["SG-027 ZIMMERMAN"], "rightBack": []},
            {"rightArm": "SG-027 ZIMMERMAN", "rightBack": None},
            set(),
            None,
            weapon_bay=True,
        )
        self.assertIn("(NOTHING)", cands["rightBack"])

        # 3. core_api validates non-Pydantic Pyodide payloads cleanly with ValueError (incl. nested types & huge weight ints)
        from backend.core_api import run_optimize_payload, run_upgrades_payload
        for bad_payload in (
            {"locked": "bad"},
            {"locked": {"head": ["HD-011 MELANDER"]}},
            {"locked": {"head": {"k": "v"}}},
            {"excluded": 123},
            {"excluded": "RF-024 TURNER"},
            {"excluded": [["RF-024 TURNER"]]},
            {"leg_types": "Bipedal"},
            {"leg_types": [{}]},
            {"preset": []},
            {"current_build": "bad"},
            {"owned": {"head": "HD-011 MELANDER"}},
            {"owned": {"head": [["HD-011 MELANDER"]]}},
            {"mission_id": []},
            {"archetype": []},
        ):
            with self.assertRaises(ValueError, msg=f"Expected ValueError for {bad_payload}"):
                run_optimize_payload(bad_payload)
        with self.assertRaises(ValueError):
            run_upgrades_payload({"owned": {"head": "HD-011 MELANDER"}})
        with self.assertRaises(ValueError):
            run_upgrades_payload({"owned": {"fcs": [{}]}})
        with self.assertRaises(ValueError):
            run_upgrades_payload({"owned": {}, "locked": {"head": ["x"]}})
        # Huge JSON int weights must not raise OverflowError
        self.assertIsNone(run_optimize_payload({"weights": {"ap": 10**400}})["error"])
        self.assertIsNone(run_optimize_payload({"mission_id": "ch1_illegal_entry", "weights": {"ap": 10**400}})["error"])

    def test_melee_boost_scaling_booster_reason_gate_and_smooth_scan_cd(self) -> None:
        from backend.missions import get_mission
        from backend.scoring import _explain_build, resolve_weights, score_build
        from backend.stats import compute_ac_stats

        m = get_mission("ch5_coral_release")
        w = resolve_weights(m["preset_base"])
        base = {
            "rightArm": "SG-027 ZIMMERMAN", "leftArm": "Vvc-770LB",
            "rightBack": "SB-033M MORLEY", "leftBack": "Vvc-703PM",
            "head": "VE-44B", "core": "NACHTREIHER/40E",
            "arms": "VP-46D", "legs": "2C-3000 WRECKER",
            "fcs": "IA-C01F: OCELLUS", "generator": "IB-C03G: NGI 000",
            "booster": "ALULA/21E", "expansion": "ASSAULT ARMOR",
        }
        st_alula = compute_ac_stats(base)
        st_fluegel = compute_ac_stats({**base, "booster": "FLUEGEL/21Z"})
        st_verrill = compute_ac_stats({**base, "head": "HD-033M VERRILL"})

        # 1. Higher meleeBoost must strictly outscore lower meleeBoost when other stats are equal
        sc_mb_low = score_build({**st_alula, "meleeBoost": 500.0}, w, m["preset_base"], "melee_rush", m, True)
        sc_mb_high = score_build({**st_alula, "meleeBoost": 680.0}, w, m["preset_base"], "melee_rush", m, True)
        self.assertGreater(sc_mb_high, sc_mb_low)

        # 2. Scan CD curve must be smooth between 4.8s (VE-44B) and 5.4s (VERRILL), no cliff
        sc_48 = score_build({**st_alula, "scanStandbyTime": 4.8}, w, m["preset_base"], "melee_rush", m, True)
        sc_54 = score_build({**st_alula, "scanStandbyTime": 5.4}, w, m["preset_base"], "melee_rush", m, True)
        self.assertGreater(sc_48, sc_54)
        self.assertLess(sc_48 - sc_54, 0.5)

        # 3. Explanation only praises Booster for melee when MeleeAttackThrust >= 12000
        reasons_alula = _explain_build(base, st_alula, m["preset_base"], "melee_rush", mission=m)
        reasons_fluegel = _explain_build({**base, "booster": "FLUEGEL/21Z"}, st_fluegel, m["preset_base"], "melee_rush", mission=m)
        self.assertFalse(any("+ Booster ALULA/21E" in r for r in reasons_alula))
        self.assertTrue(any("+ Booster FLUEGEL/21Z" in r for r in reasons_fluegel))

        # 4. VERRILL outscores VE-44B on Coral Release instead of losing to the old 5.0s scan cliff
        sc_ve44b = score_build(st_alula, w, m["preset_base"], "melee_rush", m, True)
        sc_verrill = score_build(st_verrill, w, m["preset_base"], "melee_rush", m, True)
        self.assertGreater(sc_verrill, sc_ve44b)


if __name__ == "__main__":
    unittest.main(verbosity=2)
