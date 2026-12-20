# Phân tích Chi tiết Cơ chế Chọn Build & Kiểm toán Logic Hệ thống (AC6 Build Optimizer)

**Ngày:** 2026-12-21  
**Phạm vi phân tích:** Toàn bộ pipeline từ Frontend (`static/app.js`) → API (`backend/main.py`) → Save & Mission Inference (`backend/save_parser.py`, `backend/missions.py`, `data/missions.json`) → Tính chỉ số (`backend/stats.py`, `data/parts_data.json`) → Thuật toán tối ưu & Nâng cấp (`backend/optimizer.py`).  
**Baseline kiểm thử:** `python -m unittest discover -s tests -v` — 54/54 tests pass trước kiểm toán.

---

## Mục lục
1. [Phần 1: Phân tích cực kỳ chi tiết cách app chọn ra lối build phù hợp](#phần-1-phân-tích-cực-kỳ-chi-tiết-cách-app-chọn-ra-lối-build-phù-hợp)
   - [1.1. Sơ đồ luồng End-to-End](#11-sơ-đồ-luồng-end-to-end)
   - [1.2. Tầng 0: Nhập kho đồ, Save Parser & Suy đoán Mission](#12-tầng-0-nhập-kho-đồ-save-parser--suy-đoán-mission)
   - [1.3. Tầng 1: Tiền xử lý vũ khí & Tính toán chỉ số AC (`stats.py`)](#13-tầng-1-tiền-xử-lý-vũ-khí--tính-toán-chỉ-số-ac-statspy)
   - [1.4. Tầng 2: Giải quyết ngữ cảnh Mission/Preset, Trọng số & Lọc Ứng viên](#14-tầng-2-giải-quyết-ngữ-cảnh-missionpreset-trọng-số--lọc-ứng-viên)
   - [1.5. Tầng 3: Suy luận Archetype chủ đạo](#15-tầng-3-suy-luận-archetype-chủ-đạo)
   - [1.6. Tầng 4: Pha 1 — Beam Search 4 vũ khí theo Archetype](#16-tầng-4-pha-1--beam-search-4-vũ-khí-theo-archetype)
   - [1.7. Tầng 5: Pha 2 — Ghép Frame & Inner bằng Multi-seed Coordinate Ascent](#17-tầng-5-pha-2--ghép-frame--inner-bằng-multi-seed-coordinate-ascent)
   - [1.8. Tầng 6: Hàm chấm điểm tổng hợp `score_build`](#18-tầng-6-hàm-chấm-điểm-tổng-hợp-score_build)
   - [1.9. Tầng 7: Chọn Top K đa dạng, Giải thích & Gợi ý Nâng cấp Shop](#19-tầng-7-chọn-top-k-đa-dạng-giải-thích--gợi-ý-nâng-cấp-shop)
2. [Phần 2: Báo cáo Kiểm toán Lỗi Logic từ 3 Agent chuyên trách](#phần-2-báo-cáo-kiểm-toán-lỗi-logic-từ-3-agent-chuyên-trách)
   - [2.1. Tổng hợp mức độ & Ma trận tác động](#21-tổng-hợp-mức-độ--ma-trận-tác-động)
   - [2.2. Nhóm A (Agent 1): Công thức chỉ số, Derived Stats & Chẩn đoán Build](#22-nhóm-a-agent-1-công-thức-chỉ-số-derived-stats--chẩn-đoán-build)
   - [2.3. Nhóm B (Agent 2): Lọc ứng viên, Ràng buộc, Thuật toán tìm kiếm & Shop Upgrades](#23-nhóm-b-agent-2-lọc-ứng-viên-ràng-buộc-thuật-toán-tìm-kiếm--shop-upgrades)
   - [2.4. Nhóm C (Agent 3): Hàm chấm điểm, Mission/Save Inference & Đồng bộ Frontend–Backend](#24-nhóm-c-agent-3-hàm-chấm-điểm-missionsave-inference--đồng-bộ-frontendbackend)
3. [Phần 3: Đề xuất Cải thiện & Nâng cao Năng lực Tạo Build](#phần-3-đề-xuất-cải-thiện--nâng-cao-năng-lực-tạo-build)

---

## Phần 1: Phân tích cực kỳ chi tiết cách app chọn ra lối build phù hợp

### 1.1. Sơ đồ luồng End-to-End

```mermaid
flowchart TD
    A["Input: Save .sl2 / Demo + OS Tuning + Locks/Excludes + Leg Filter"] --> B["save_parser: Giải mã EquipData & suy đoán Mission (Tier 1 / Tier 2)"]
    B --> C["app.js -> /api/optimize: preset, weights, mission_id, use_mission_preset"]
    C --> D["_resolve_mission_context(): Chọn effective preset + weights"]
    D --> E["_build_candidates(): Lọc part theo kho, lock, exclude, leg_types, Weapon Bay"]
    E --> F["_select_active_archetypes(): Chọn tối đa 6/7 PvE Archetype khả dĩ"]
    F --> G["Vòng lặp theo từng Archetype"]
    G --> H["_generate_weapon_loadouts(): Beam Search (width=36) 4 vũ khí"]
    H --> I["_optimize_frame_for_weapons(): Chọn lọc pool + 6 seed Core/Gen + 2-pass Coordinate Ascent + pair scan"]
    I --> J["score_build(): Chuẩn hóa NORM_REF + synergy + mission/preset/archetype adj + required bonus"]
    J --> K["_select_diverse(): Chọn Top K đa dạng archetype & khác >=2 slot"]
    K --> L["_explain_build() & analyze_build(): Xuất Top K + so sánh baseline"]
```

---

### 1.2. Tầng 0: Nhập kho đồ, Save Parser & Suy đoán Mission

1. **Đọc file save `AC60000.sl2` (`backend/save_parser.py`):**
   - `_extract_user_data0` mở container `BND4`, giải mã AES-128-CBC bằng `SL2_AES_KEY`, kiểm tra MD5.
   - `_find_section` tìm `GameDataMan` → `EquipData`. Từ đó đọc 11 slot đang trang bị tại `EQ_SLOT_OFFSETS` (không có Expansion) và tối đa 1024 ô kho đồ tại `EQ_INVENTORY_OFFSET = 0x290`.
   - Sở hữu vũ khí được tách **nghiêm ngặt theo từng slot** thông qua `_unit_slot_for_id(unit_id)`: prefix `10` → `rightArm`, `15/20` → `leftArm`, `25/35` → `leftBack`, `30` → `rightBack`.
   - `OsReinforce` chỉ kiểm tra toàn 0 (`empty`) hay có dữ liệu (`present_manual`), không giải mã từng cấp OS Tuning; người dùng tự kéo slider trên UI.
2. **Suy đoán Mission tiếp theo (`infer_mission_progress`):**
   - `parse_mission_sections` đọc `MissionFlag` (cặp `(mid, state)`) và `MissionAchieve` (cặp `(mid, rank)` với `0xFF` là chưa clear).
   - **Tier 1 (`save_flags`):** Đối chiếu `save_mission_ids` của 56 mission trong `data/missions.json`. Màn coi là `cleared` nếu có rank `!= 0xFF` hoặc `MissionFlag != 0`; coi là `open` nếu có `MissionFlag == 0` và chưa cleared. Điều kiện dùng Tier 1: `inferred_ch <= max_open_ch + 1` (nếu có open) hoặc `inferred_ch <= max_cleared_ch + 1` (nếu chỉ có cleared).
   - **Tier 2 (`inventory_inferred`):** `_infer_chapter_from_inventory` lấy `max(highest_clue_ch, count_ch)` dựa trên `clue_parts` và ngưỡng số lượng part độc nhất (`48 / 60 / 90 / 135`), rồi dùng một số mốc part đặc trưng (`HI-16: GU-Q1`, `SONGBIRDS`, `VE-60SNA`, `EPHEMERA`, `WLT 011`...) để đoán mission gợi ý.
3. **Khởi tạo từ Frontend (`static/app.js`):**
   - Khi load save/demo (`applySaveData`), nếu `missionSelectionMode === "auto"` và có `recommended_mission_id`, UI tự gọi `selectMission(recId)`, ghi đè `state.preset = m.preset_base` và `state.weights = { ...m.weights }`, đồng thời đặt `state.useMissionPreset = true`.
   - Nếu người dùng bấm thẻ Preset khác trong khi đã chọn Mission, `renderPresets` đặt `state.useMissionPreset = false` nhưng giữ nguyên `state.missionId`.

---

### 1.3. Tầng 1: Tiền xử lý vũ khí & Tính toán chỉ số AC (`stats.py`)

#### A. Derived Stats cho 231 parts (`_add_unit_derived_stats`, chạy lúc khởi tạo `CATALOG`)
- **Chu kỳ bắn & DPS/IPS/Acc.IPS:**
  - `atk`, `imp`, `acc` = giá trị nhân số viên/loạt (`val[0] * val[1]` nếu là list).
  - Xử lý `SINGLE_BULLET_RAPID_FIRE_UNITS` (chia `RapidFire` cho `bullet_group`), kẹp `RapidFire` theo `HomingLockDelay + HomingLockTime` nếu có cả hai.
  - Xử lý `ReloadType == "Single Shot"` (`mag_size = bullet_group`) và `"Overheat"` (tính số phát trước khi quá nhiệt từ `ATKHeatBuildup`, `Cooling`, `CoolingDelay`).
  - Tính sustained `dps`, `ips`, `acc_ips` theo 4 nhánh: (1) có `RapidFire` → gộp `reload_time + mag_dump + lock_time`; (2) `ConsecutiveHits` (melee) → ước lượng chu kỳ `max(2.6 + 0.65 * ch, cool_delay + 1000 / max(cool, 100))`; (3) có `ReloadTime` → `reload_time + lock_time + lock_delay`; (4) fallback `0.25 * atk`.
  - Nhân hệ số tin cậy PvE (`pve_hit_factor`): `0.5` cho `Napalm/Pulse Shield/Jamming Bomb Launcher`, `0.72` cho `Active Homing Missile Launcher`, `0.75` cho `Cluster Missile Launcher`.
- **Phân loại tầm & vai trò chiến đấu:**
  - `_range`: ưu tiên `IdealRange`; nếu thiếu (và không phải shield/melee/homing) thì tra `COMBAT_RANGE_BY_DESC` (hoặc `Spread Bazooka` theo `BlastRadius`), cuối cùng fallback `min(EffectiveRange, 230.0)`.
  - `_range_band`: `"shield"`, `"mid"` (nếu `_is_ranged_melee`), `"melee"`, `"missile"` (`WeaponType == "Homing"`), `"close"` (`< 140m` hoặc Thrower/Flamethrower), `"long"` (`>= 260m`), còn lại `"mid"`.
  - Các cờ tác chiến: `_is_en_weapon = bool(IsEnergyFirearmSpec)`, `_has_hard_stance` (13 `Description` đứng khựng), `_has_charge_stance`, `_has_aoe` (`BlastRadius >= 5` hoặc nhóm vũ khí AoE), `_is_low_ammo`, `_recoil_load`, `_pa_interference`.

#### B. Tính chỉ số toàn AC (`compute_ac_stats`)
- **Ràng buộc hợp lệ (`valid`):** Không `overburdened` (`legs_load <= legs.LoadLimit`), không `armsOverburdened` (`rightArm.Weight + leftArm.Weight <= arms.ArmsLoadLimit`), không `enShortfall` (`total_en_load <= floor(gen.ENOutput * 0.01 * core.GeneratorOutputAdj)`). Riêng `Tank` bỏ qua `booster` (`NONE`).
- **Phòng thủ & Trọng lượng:**
  - `effectiveAP` (k/e/x và trung bình) dùng công thức AC6: `AP / ((2000 - Defense) / 1000) * (1 + 0.03 * os_mitigation)`.
  - `weightClass`: `<65k` Lightweight, `<=75k` Midweight, `<80k` Deadweight, `>=80k` Heavyweight; `isDeadweight = (not is_tank) and 75000 < total_weight < 80000`.
- **Cơ động & EN:**
  - Tốc độ (`boostSpeed`, `qbSpeed`, `abSpeed`, `upwardSpeed`, `meleeBoost`) tính bằng `piecewise_linear` theo `totalWeight / 10000` (riêng `FORTALEZA` và `BORNEMISSZA`/`VE-42B` dùng bảng breakpoint riêng) nhân thêm `OVERWEIGHT_BP` nếu quá tải.
  - `Tetrapod` tính thêm `hoverSpeed` và `hoverQBSpeed`.
  - `enSupplyEfficiency` nội suy tuyến tính theo `en_output - total_en_load` (từ `1500` đến `16500`). `Coral` generator tính `fullRechargeTime` qua `enRedlineDelay` và `PostRecoveryENSupply`.
- **Hỏa lực, OS Tuning & FCS Synergy:**
  - Mỗi vũ khí không phải shield nhận `dmg_mult` từ `MeleeSpec` của tay (nếu `IsMeleeSpec`), OS Tuning (`melee`/`kinetic`/`explosive`/`energy`), và `EnergyFirearmSpec` của generator (nếu `_is_en_weapon`). `directDps` nhân thêm OS `direct_hit`.
  - `rangeSynergy` tính trung bình khớp FCS cho từng vũ khí (`MissileLockCorrection + MultiLockCorrection` cho Homing; `CloseRangeAssist + melee_boost` cho Melee; `Close/Medium/LongRangeAssist` theo `_range`).
  - `targetTracking` nội suy theo `Arms.FirearmSpecialization` (nhân phạt nặng nếu quá tải tay).

---

### 1.4. Tầng 2: Giải quyết ngữ cảnh Mission/Preset, Trọng số & Lọc Ứng viên

1. **`_resolve_mission_context` & `resolve_weights`:**
   - Nếu `mission` tồn tại và `use_mission_preset=True`: lấy `eff_preset = mission["preset_base"]`, trọng số cơ sở lấy từ `custom_weights` (nếu non-empty) hoặc `mission["weights"]`.
   - Ngược lại: giữ `eff_preset = preset_id` của người dùng và `custom_weights` (hoặc `PRESETS[eff_preset]["weights"]`).
   - `resolve_weights` kẹp các trọng số trong `[0, 100]`, bỏ qua `NaN/Inf`, nếu tổng `<= 0` thì đặt toàn bộ thành `50.0`.
2. **`_build_candidates`:**
   - Kiểm tra khóa trùng giữa `rightArm`/`rightBack` hoặc `leftArm`/`leftBack` (luật Weapon Bay), kiểm tra xung đột `locked` vs `excluded`, kiểm tra part có hợp lệ cho slot với `weapon_bay` không.
   - Khi `owned is None` (Full catalog), lấy toàn bộ part hợp lệ từ `CATALOG`; khi có `owned`, `_owned_for_slot` gộp thêm `rightArm` vào `rightBack` và `leftArm` vào `leftBack` nếu `weapon_bay=True`.
   - Lọc bỏ `excluded`, lọc `legs` theo `allowed_leg_types` (với slot không bị khóa), xử lý cặp `booster == "(NOTHING)"` ↔ chỉ chân `Tank` và `booster` thật ↔ loại chân `Tank`.

---

### 1.5. Tầng 3: Suy luận Archetype chủ đạo

Hệ thống định nghĩa **7 Archetype PvE** (`ARCHETYPES`), mỗi archetype có `leg_types`, `preferred_expansion`, và `max_hard_stance`:
- `melee_rush` (`Bipedal, RJ`, `max_hard_stance=1`)
- `mid_kinetic` (`Bipedal, RJ, Tetrapod`, `max_hard_stance=1`)
- `energy_spec` (`Mọi chân`, `max_hard_stance=2`)
- `tetra_artillery` (`Tetrapod`, `max_hard_stance=4`)
- `tank_juggernaut` (`Tank`, `max_hard_stance=4`)
- `missile_kite` (`RJ, Bipedal, Tetrapod`, `max_hard_stance=0`)
- `pulse_breaker` (`Mọi chân`, `max_hard_stance=2`)

`_select_active_archetypes` gộp danh sách theo thứ tự:
1. **`boost`** (`_detect_lock_boosted_archetypes`): Nếu người dùng khóa vũ khí melee → đẩy `melee_rush`; khóa súng Energy hoặc Gen `EnergyFirearmSpec >= 120` → đẩy `energy_spec`; khóa vũ khí PA `>= 200` → đẩy `pulse_breaker`; khóa `>= 2` pháo stance → đẩy `tetra_artillery`, `tank_juggernaut`; khóa `>= 2` homing → đẩy `missile_kite`; khóa chân Tank/Tetra/RJ → đẩy archetype tương ứng.
2. **`order`**: Nếu `mission and use_mission_preset` → lấy `mission["preferred_archetypes"]` trước rồi nối phần còn lại; nếu không → lấy thứ tự cố định theo `preset_id`.
3. **Sàng lọc:** Loại bỏ archetype không có chân phù hợp trong `cands["legs"]`, hoặc không đủ part đặc trưng trong kho (trừ khi nằm trong `boost` hoặc `preset_id == "pve_shield"`). Trả về tối đa **6 archetype** (`active[:6]`).

---

### 1.6. Tầng 4: Pha 1 — Beam Search 4 vũ khí theo Archetype

Với mỗi `aid` trong `active_archetypes`, app gọi `_generate_weapon_loadouts` (lấy `loadouts_per_arch = 4` bộ nếu `>= 4` archetype, hoặc `6` bộ nếu `< 4`):
1. **Ước lượng ngân sách (`_estimate_capacity_budget`):** Tính trần `weapon_weight_cap` từ chân có `LoadLimit` lớn nhất (trong `arch_legs`) trừ tổng trọng lượng nhỏ nhất của Frame/Inner; tính `weapon_en_cap` từ `max_en_output` trừ EN nhỏ nhất của Frame/Legs/Inner.
2. **Xếp hạng từng slot (`ranked[slot]`):** Chấm điểm từng part bằng `_unit_quick_score` (tính từ `_dps`, `_direct_dps`, `_ips`, `_acc_ips`, trừ chi phí Weight/EN, cộng/trừ theo mission/preset và ái lực archetype). Giữ **Top 10** theo điểm + **4 món nhẹ nhất** (Weight + 8*EN) + các `required_weapons` của mission nếu có trong kho.
3. **Beam Search (`beam_width = 36`):** Duyệt tuần tự `rightArm → leftArm → rightBack → leftBack`:
   - Chặn trùng vũ khí trên cùng cặp tay-vai (`combo[0] == combo[2]`, `combo[1] == combo[3]`).
   - Khi slot chưa khóa: cắt tỉa nếu vượt `weapon_weight_cap` / `weapon_en_cap`, vượt `stance_cap`, lặp melee lao tới (trừ cặp có `VE-67LLA`), `>= 2` Shotgun, `>= 1` súng tay gắn trên vai qua Weapon Bay (`cur_bay_guns`), hoặc `>= 2` súng phá khiên trong `pulse_breaker`.
   - Cộng điểm hiệp lực giữa các slot đã chọn trước (`has_high_stagger` thưởng melee/direct-hit; gần tầm bắn thưởng `+12.0`), và phạt nhẹ nếu ước lượng tổng cân nặng vượt 75,000 với 3 archetype cơ động.
   - Nếu `next_beam` rỗng, kích hoạt fallback từ 3 món nhẹ nhất + top 1 của slot.
4. **Hậu lọc (`fits_archetype_identity` & đa dạng vũ khí):** Ưu tiên các bộ 4 vũ khí đúng bản sắc archetype (`>= 2` homing không stance cho `missile_kite`, `>= 2` EN cho `energy_spec`, có lunging melee cho `melee_rush`, có PA `>= 200` cho `pulse_breaker`), và chọn các bộ khác nhau ít nhất 2 slot từ bộ thứ 4 trở đi.

---

### 1.7. Tầng 5: Pha 2 — Ghép Frame & Inner bằng Multi-seed Coordinate Ascent

Với từng bộ 4 vũ khí (`w4`) của từng archetype, `_optimize_frame_for_weapons` thực hiện:
1. **Rút gọn ứng viên theo `_weapon_profile(w4)` (`_select_frame_inner_for_weapons`):**
   - **Legs (tối đa 5):** Top 3 theo `leg_key` (ưu tiên nhẹ `<75k` cho archetype cơ động, tránh Tank khi có lunging melee) + chân `LoadLimit` cao nhất + chân nhẹ nhất.
   - **Arms (tối đa 9):** Lọc `ArmsLoadLimit >= arms_load`; chọn Top 5 theo `arm_key` (ưu tiên `MeleeSpec` nếu build cận chiến, `FirearmSpec + RecoilControl` nếu bắn súng, AP nếu thuần missile/lửa) + 2 tay nhẹ nhất + 2 tay `ArmsLoadLimit` cao nhất.
   - **FCS (tối đa 5):** Top 4 khớp trọng số tầm bắn `(w_close, w_mid, w_long, w_msl)` + 1 FCS EN thấp nhất.
   - **Generator (tối đa 7):** Top 5 theo `gen_key` (cộng điểm `EnergyFirearmSpec` nếu `en_ratio >= 0.35`, ưu tiên Combustion cho `melee_rush`/`missile_kite`, Coral cho `tetra_artillery`) + 2 Gen `ENOutput` cao nhất.
   - **Core (tối đa 10):** Top 2 theo từng tiêu chí `GeneratorOutputAdj`, `GeneratorSupplyAdj`, `BoosterEfficiencyAdj`, `AP+Stability`, và 2 Core nhẹ nhất.
   - **Booster (tối đa 6):** Sắp xếp theo `MeleeAttackThrust` (nếu có melee), `QBJetDuration` (cho `tetra_artillery`), `Thrust/ABThrust` (cho `missile_kite`), hoặc `Thrust/QB` + 1 Booster EN thấp nhất.
   - **Head (tối đa 5):** Top 4 theo AP+Stability + 1 Head nhẹ nhất.
2. **Tạo hạt giống & Khôi phục khả thi (cho từng `leg` trong `sel["legs"][:5]`):**
   - Tạo tối đa 6 cặp hạt giống `(core, generator)` (`cg_seeds`) ghép generator top với Core khớp nhất (`SupplyAdj` cho Coral, `OutputAdj` cho EN Spec `>= 120`), kèm cặp `(cores_out[0], gens_out[0])`, `(cores_out[0], best_en_spec_gen)`, `(cores_sup[0], coral_gens[0])`.
   - Nếu cả 6 seed đều invalid (Overweight/ArmsOverburdened/ENShortfall), chạy vòng lặp 5 lớp (`generator × core × arms × booster × fcs`) để tìm 1 build khả thi làm nền.
3. **Tối ưu leo đồi (`Coordinate Ascent`):**
   - Lấy tối đa **2 seed tốt nhất** (`valid_seeds[:2]`).
   - Chạy tối đa 2 pass tối ưu đơn slot lần lượt trên `arms → fcs → core → generator → head → booster` (dùng `eval_cache` để tránh tính lại).
   - Sau pass 0, chạy thêm **quét cặp `(core, generator)`** trên `sel["core"][:4] × sel["generator"][:4]` để thoát cực trị cục bộ (ví dụ nhảy đồng thời sang `VE-40A + VE-20B`).
   - Trả về tối đa `max_results = 2` build tốt nhất cho mỗi bộ vũ khí.

---

### 1.8. Tầng 6: Hàm chấm điểm tổng hợp `score_build`

Mỗi build hợp lệ được chấm điểm theo công thức:
$$\text{Score} = \left(\frac{\sum w_k \cdot s_k}{\sum w_k} + \text{adj} - \text{empty\_penalty}\right) \times 100$$
(cộng thêm `+40.0` từ `_required_weapon_bonus` nếu lắp vũ khí bắt buộc của mission và `+6.0` nếu `preset_id == "pve_auto"` và archetype thuộc `lock_boosted`).

1. **6 thành phần chuẩn hóa qua `NORM_REF`:**
   - `s_ap = effectiveAP / 16000 + 0.08 * (shieldMitigation / 100)`
   - `s_stab = attitudeStability / 2300 + 0.12 * (attitudeRecovery / 150)`
   - `s_spd`: `0.50 * eff_boost/385 + 0.28 * eff_qb/430 + 0.14 * qb_rel_score + 0.08 * vert_score` (Tetrapod lấy `0.35 * boost + 0.65 * hover`, cộng `7%` `eff_qb` nếu `qbJetDuration >= 0.38`).
   - `s_en`: Nếu `Coral` → `0.35 * cap/4000 + 0.35 * min(1, postRec/cap) + 0.30 * max(0.3, 1.15 - redline/4.2) + (0.08 if coreSupplyAdj>=106)`; ngược lại → `0.50 * enSupplyEff/9000 + 0.25 * cap/4000 + 0.25 * max(0, 1.25 - fullRecharge/2.2)`.
   - `s_stag = 0.45 * ips/1100 + 0.55 * accIps/650`
   - `s_dmg = (0.48 * dps/1800 + 0.52 * directDps/3100) * (0.52 + 0.48 * min(1.15, rangeSynergy)) * (0.78 + 0.22 * min(1.2, targetTracking/100))`
2. **Các hệ số điều chỉnh `adj`:**
   - **Cơ chế chung:** Deadweight (`-0.08`), `effectiveFiringStance >= 2` (`-0.09*(n-1)`), Stagger-Punish hoàn chỉnh (`+0.04`) hoặc thuần EN (`+0.03`), 2+ lunging melee (`-0.05`), Tank + lunging melee (`-0.14`), EN Firearm Spec (`+0.10`/`+0.06`/`-0.04`), Melee Spec + Melee Boost (`+0.03`/`-0.02`), tay Firearm Spec `< 80` khi dùng súng (`-0.10`/`-0.06`) vs `>= 115` (`+0.03`), lệch `rangeSynergy < 0.90` (tối đa `-0.09`), quá tải `recoilLoad`.
   - **Theo Mission (`if mission:`):** `defense_bias` (`±0.06`), `lowAmmoCount` ở màn dài (`-0.05`/`-0.14`), `aoe_bonus`, `shield_break_bonus` theo `maxPAInterference`, `vertical_bonus`, `tank_penalty`, `tight_corridor` phạt `>=3` homing (`-0.03`), và `preferred_archetypes` (`+0.06` nếu khớp, `-0.10` nếu lệch khi `use_mission_preset=True`).
   - **Theo Preset (`elif` khi không có `mission`):** cộng/trừ riêng cho `pve_boss`, `pve_mission`, `pve_tank`, `pve_shield`.
   - **Theo Archetype:** thưởng/phạt giữ bản sắc `tetra_artillery`, `missile_kite`, `energy_spec`, `melee_rush`, `mid_kinetic`.

---

### 1.9. Tầng 7: Chọn Top K đa dạng, Giải thích & Gợi ý Nâng cấp Shop

- **`_select_diverse`:** Sắp xếp toàn bộ ứng viên theo điểm giảm dần. Nếu `prefer_archetype_spread=True` (tất cả trừ `pve_tank`), lượt 1 chọn tối đa 1 đại diện cao điểm nhất cho mỗi archetype khác nhau miễn đạt ngưỡng sàn `score >= 0.78 * top_score` (hoặc `1.22 * top_score` nếu điểm âm) và khác các build đã chọn ít nhất 2 slot (`_build_diff_count`). Sau đó điền tiếp phần còn thiếu theo ngưỡng khác biệt `min_diff` giảm dần `3 → 2 → 1`.
- **`_explain_build` & `analyze_build`:** Sinh tối đa 4 lý do hợp màn/hợp archetype và chẩn đoán điểm mạnh/vấn đề của từng build lẫn build hiện tại (`baseline`).
- **`compute_shop_upgrades`:** Chạy `optimize_builds(top_k=1)` lấy `owned_best` làm nền, thử thay thế **từng slot đơn lẻ** bằng mọi part chưa sở hữu trong catalog để tìm các món có `score_delta > 0.15` (Top 12), đồng thời chạy `optimize_builds(owned=None, top_k=1)` để xuất `dream_build` và danh sách `missing_parts`.

---

## Phần 2: Báo cáo Kiểm toán Lỗi Logic từ 3 Agent chuyên trách

### 2.1. Tổng hợp mức độ & Ma trận tác động

Tổng số lỗi/bất nhất đã kiểm chứng thực nghiệm: **29 vấn đề** (**3 Critical**, **9 High**, **13 Medium**, **4 Low**).

| Mức độ | Số lượng | Tác động chính |
|---|---:|---|
| **Critical** | 3 | Báo lỗi "Không tìm thấy build hợp lệ" dù tồn tại nhiều build hợp lệ (`Weapon Bay`, `ArmsLoadLimit`, `Lock slot sau`). |
| **High** | 9 | Sai lệch thông số DPS/Overheat (`VP-60LT`, `ORBT`, `HUXLEY`), bỏ qua Preset người dùng khi có Mission, nhận diện nhầm save Ch2/NG+ thành Ch1, bỏ sót Gen nhẹ/Head EN thấp, `dream_build` yếu hơn mua 1 món lẻ, mất cân bằng Tank/Coral trong `score_build`, lệch ±13 điểm giữa kết quả và `baseline`. |
| **Medium** | 13 | Tắt archetype khi dual-wield cùng 1 súng, `locked legs` vượt rào `leg_types`, `cur_bay_guns` ép vũ khí vai yếu, mâu thuẫn trong `missions.json`, desync Expansion & Booster trên UI, `compute_shop_upgrades` dùng sai `archetype_id`. |
| **Low** | 4 | Quét cặp `(core, gen)` cắt ở `[:4]`, phân loại build rỗng, ngưỡng `_is_low_ammo`, bất đối xứng `+6.0` `lock_boosted`. |

---

### 2.2. Nhóm A (Agent 1): Công thức chỉ số, Derived Stats & Chẩn đoán Build

#### [A1-1] `[High]` `VP-60LT` (Laser Turret) chia `MagazineRounds` cho `bullet_group` làm giảm 10 lần DPS/IPS
- **Vị trí:** `backend/stats.py:158`, `188-202` (`_add_unit_derived_stats`)
- **Nguyên nhân:** `VP-60LT` có `AttackPower: [146, 10]` (`bullet_group=10`, `atk=1460`), `MagazineRounds: 3.0` (3 turret/băng), `RapidFire: 0.9`, `ReloadTime: 5.0`. Dòng 188 chia `group_mag = 3.0 / 10.0 = 0.3` (`<= 1.0`), khiến `mag_dump = 0.0` và `dps = 0.3 * 1460 / 5.0 = 87.6` thay vì chu kỳ thực ~7.22s cho 3 turret (~`606.5` raw DPS).
- **Ví dụ kiểm chứng:** `VP-60LT` → `_dps: 87.6`, `_ips: 48.6`, `_acc_ips: 23.4`.

#### [A1-2] `[High]` Vũ khí Overheat Orbit (`45-091 ORBT`, `BO-044 HUXLEY`) thiếu `ATKHeatBuildup` nên được tính 100% uptime vô hạn
- **Vị trí:** `backend/stats.py:173-182`, `199-204` (`_add_unit_derived_stats`)
- **Nguyên nhân:** Cả hai Orbit có `ReloadType="Overheat"`, `Cooling` và `CoolingDelay` đầy đủ nhưng `ATKHeatBuildup: None` trong `parts_data.json`. `heat = 0.0` làm `heat_per_shot <= 0`, `mag_size` và `reload_time` giữ `NaN`, rơi vào nhánh `else` (dòng 204) lấy nguyên `burst_dps/ips/acc` không trừ thời gian nguội.
- **Ví dụ kiểm chứng:** `45-091 ORBT` → `_dps: 144.0, _ips: 70.0, _acc_ips: 39.0`; `BO-044 HUXLEY` → `_dps: 156.8, _ips: 218.4, _acc_ips: 84.0`.

#### [A1-3] `[High]` `analyze_build` bỏ qua kiểm tra `MissileLockCorrection` trên build lai và thiếu hoàn toàn kiểm tra `LongRangeAssist`
- **Vị trí:** `backend/stats.py:783-801` (`analyze_build`)
- **Nguyên nhân:** Kiểm tra `MissileLockCorrection < 95` (dòng 797) nằm trong nhánh `elif` của `if non_homing:` (dòng 785), nên cứ có ≥1 súng thường đi kèm tên lửa thì không bao giờ kiểm tra khóa tên lửa. Ngoài ra nhánh `if non_homing:` chỉ kiểm tra `<140m` và `140–259m`, bỏ quên `>= 260m` (`LongRangeAssist`).
- **Ví dụ kiểm chứng:** `RF-024 TURNER + 2 tên lửa + OCELLUS` (`MissileLock=45`) không báo lỗi khóa chậm; `VE-60LCB + VE-60SNA + OCELLUS` (`avgWeaponRange=290.0`, `LongRangeAssist=3`) không báo lỗi FCS tầm xa.

#### [A1-4] `[Medium]` `44-143 HMMR` (Plasma Thrower) bị gán cờ lunging melee và cảnh báo sai "Tank Melee Thrust = 0"
- **Vị trí:** `backend/stats.py:248`, `503`, `570-571`, `594`, `830-849`
- **Nguyên nhân:** `_is_ranged_melee` chỉ liệt kê `MOONLIGHT` và `ML-REDSHIFT`, nên roi `44-143 HMMR` bị tính vào `lungingMeleeCount`. Khi gắn lên Tank (vốn có `MeleeAttackThrust` 8141–9913, `meleeBoost` 419.5–497.1), `analyze_build` báo sai `"Chân Tank không có Booster (Melee Thrust = 0)"`, hoặc gợi ý `KIKAKU/FLUEGEL` cho `GILLS` dù `HMMR` không lao chém theo `MeleeAttackThrust`.
- **Ví dụ kiểm chứng:** `FORTALEZA + RF-024 TURNER + 44-143 HMMR` có `meleeBoost: 497.1`, `lungingMeleeCount: 1` nhưng bị gắn cảnh báo `"Melee Thrust = 0"`.

#### [A1-5] `[Medium]` `analyze_build` phân loại Archetype lệch với `optimizer._infer_archetype_id`
- **Vị trí:** `backend/stats.py:736-751` vs `backend/optimizer.py:1504-1517`
- **Nguyên nhân:** `analyze_build` xét `Tank` và `lungingMeleeCount` trước `enWeaponRatio >= 0.45` (và không kiểm tra `enFirearmSpec >= 120`), ngược thứ tự với `_infer_archetype_id`.
- **Ví dụ kiểm chứng:** `FORTALEZA + 2×VP-66LR + 2×VP-60LCS + VE-20C`: `analyze_build` gọi là `"Tank Càn quét"`, còn `_infer_archetype_id` gọi là `"energy_spec"`.

#### [A1-6] `[Medium]` Mâu thuẫn `weightClass="Deadweight"` và `isDeadweight=False` cho Tank trong khoảng 75k–80k
- **Vị trí:** `backend/stats.py:614-622`
- **Nguyên nhân:** `weight_class` gán `"Deadweight"` cho mọi build `75k–80k` không trừ Tank, trong khi `is_deadweight` có `not is_tank`. Dẫn đến `_explain_build` in `"Tank Càn quét (Deadweight, 76,260)"` cho `FORTALEZA`.

#### [A1-7] `[Low]` Thiếu chẩn đoán build 0 vũ khí & fallback im lặng khi tra Unit lạ
- **Vị trí:** `backend/stats.py:350-358`, `721-896`
- **Nguyên nhân:** Build 4 slot `(NOTHING)` được `analyze_build` phân loại `"Đa năng Tầm trung"` với `issues: []`. `CATALOG.get("Unit", unknown)` trả về `(NOTHING)` im lặng thay vì báo lỗi như các slot Frame/Inner.

#### [A1-8] `[Low]` Ngưỡng `_is_low_ammo` bất nhất giữa `EARSHOT` và `VE-60LCB`/`VP-60LCS`
- **Vị trí:** `backend/stats.py:282-289`
- **Nguyên nhân:** Chia `total_rounds / chg_ammo <= 14.0` khiến `EARSHOT` (16 viên tổng) có `low_ammo=False`, còn `VE-60LCB`/`VP-60LCS` (32 viên thường, `ChgAmmoConsumption=3`) lại bị gắn `low_ammo=True`.

---

### 2.3. Nhóm B (Agent 2): Lọc ứng viên, Ràng buộc, Thuật toán tìm kiếm & Shop Upgrades

#### [A2-1] `[Critical]` `_build_candidates` bỏ sót `"(NOTHING)"` ở cặp Weapon Bay khi `len >= 2`, gây lỗi "Không tìm thấy build hợp lệ"
- **Vị trí:** `backend/optimizer.py:506-513`, `569-581`
- **Nguyên nhân:** Khi `weapon_bay=True`, `rightArm` có `>= 2` vũ khí và `rightBack` rỗng `[]`, `_owned_for_slot` chép vũ khí tay sang `rightBack`. Điều kiện dòng 580 (`len(cands[s]) <= 1 and ...`) chỉ thêm `"(NOTHING)"` khi có tối đa 1 món, nên cả `rightArm` và `rightBack` đều không có `"(NOTHING)"`, ép AC phải gánh đủ 2 súng bên phải dù tải trọng/EN chỉ đủ cho 1 súng + vai trống.
- **Ví dụ kiểm chứng:** Kho `rightArm: ["LR-037 HARRIS", "VE-66LRA"]`, `rightBack: []`, `legs: ["NACHTREIHER/42E"]`, `generator: ["DF-GN-02 LING-TAI"]`: `weapon_bay=False` trả về 2 build hợp lệ, `weapon_bay=True` trả về `error` (0 build).

#### [A2-2] `[Critical]` `_estimate_capacity_budget` và `_generate_weapon_loadouts` hoàn toàn bỏ qua `ArmsLoadLimit`
- **Vị trí:** `backend/optimizer.py:708-752`, `823-825`, `1100-1102`
- **Nguyên nhân:** Beam search chỉ kiểm tra `LoadLimit` của chân, không tính giới hạn tổng khối lượng `rightArm + leftArm` so với `max(ArmsLoadLimit)`. Tất cả các loadout sinh ra có thể vượt `ArmsLoadLimit`, khiến `_select_frame_inner_for_weapons` loại toàn bộ (`feasible_arms = []`).
- **Ví dụ kiểm chứng:** `optimize_builds(owned=None, locked={"arms": "LAMMERGEIER/46F", "rightArm": "44-142 KRSV"}, preset_id="pve_tank")` báo không tìm thấy build hợp lệ, dù `("44-142 KRSV", "HI-32: BU-TT/A", "VE-60SNA", "VE-60SNA")` có `armsLoad = 11920 <= 11970` và hoàn toàn hợp lệ.

#### [A2-3] `[Critical]` `_generate_weapon_loadouts` không giữ chỗ Weight/EN cho các slot vũ khí bị khóa ở phía sau
- **Vị trí:** `backend/optimizer.py:811-825`
- **Nguyên nhân:** Beam duyệt từ `rightArm` đến `leftBack` chỉ cộng dồn `cur_w`/`cur_en` các slot trước. Các slot đầu xài hết ngân sách, tới slot sau bị khóa (ví dụ `leftBack = VE-60LCB`) thì dòng 823 bỏ qua check ngân sách, tạo ra toàn loadout quá tải.
- **Ví dụ kiểm chứng:** Kho `NACHTREIHER/42E` + `AG-J-098 JOSO` với `locked={"leftBack": "VE-60LCB"}` báo 0 build hợp lệ, dù lắp 2×`COQUILLETT` + `P31DUO-02` + `VE-60LCB` hoàn toàn hợp lệ (`Load 44990/48650`, `EN 2586/2678`).

#### [A2-4] `[High]` `_select_frame_inner_for_weapons` bỏ sót Generator siêu nhẹ (`VP-20S`, `AG-J-098 JOSO`) ngay cả trên Full Catalog
- **Vị trí:** `backend/optimizer.py:1143-1157`
- **Nguyên nhân:** `gens_picked` lấy top 5 theo `gen_key` (thiên về `ENOutput/Capacity/Recharge`) + top 2 `ENOutput` (`VP-20D`, `NGI 000`), nhưng không giữ Generator nhẹ nhất (khác với `arms`/`core`/`head`). Trên `mid_kinetic`, cả `VP-20S` (3800w) và `AG-J-098 JOSO` (3420w) đều bị văng khỏi pool.
- **Ví dụ kiểm chứng:** Full catalog khóa `NACHTREIHER/42E` + `HU-BEN` + `ZIMMERMAN` + `EARSHOT` + `SONGBIRDS` (`pve_boss`) báo không tìm thấy build, dù dùng `VP-20S` đạt `valid: True` (`Load 48530/48650`, `EN 2909/3706`).

#### [A2-5] `[High]` Vòng khôi phục khả thi (Feasibility Recovery) cố định `head = heads_light[0]` (nhẹ cân nhưng tốn EN), bỏ lỡ Head EN thấp
- **Vị trí:** `backend/optimizer.py:1251`, `1323-1368` (dòng `1334`, `1346`)
- **Nguyên nhân:** `heads_light[0]` (`LAMMERGEIER/44F`, 1050w) tiêu thụ tới **220 EN**, trong khi `DF-HD-08 TIAN-QIANG` (1230w) chỉ tốn **88 EN**. Vòng khôi phục cố định `head = heads_light[0]` ngoài mọi vòng lặp (tương tự `arms` chỉ thử `sel["arms"][0]` và `arms_light[0]`).
- **Ví dụ kiểm chứng:** Kho có `LING-TAI` + `NACHTREIHER/42E` + `["VERRILL", "LAMMERGEIER/44F", "TIAN-QIANG"]` trả về 0 build vì `LAMMERGEIER/44F` thiếu EN (`2453/2410`), trong khi `TIAN-QIANG` hợp lệ (`2321/2410`).

#### [A2-6] `[High]` `compute_shop_upgrades` trả về `dream_build` điểm THẤP HƠN cả việc mua 1 món lẻ (`single_upgrades[0]`)
- **Vị trí:** `backend/optimizer.py:624-626`, `779-789`, `1642`, `1869-1882`
- **Nguyên nhân:** `score_build` chỉ tính `maxPAInterference` cho `shield_break_bonus`, nhưng `_unit_quick_score` cộng full bonus phá khiên cho **mỗi slot**. Ở màn có `shield_break_bonus`, Beam Search nhét `KRANICH/60Z` vào cả 2 vai ở mọi nhánh `melee_rush`, đẩy `(KRANICH/60Z + SONGBIRDS)` ra ngoài Top 4 loadout. Do đó `dream_build` đạt điểm thấp hơn `owned_best` + mua 1 `KRANICH/60Z`.
- **Ví dụ kiểm chứng:** `compute_shop_upgrades(DEMO_PRESETS["midgame"]["owned"], mission_id=...)`:
  - `ch1_attack_the_watchpoint`: `dream_build` **129.57** < `single_upgrades[0]` (`KRANICH/60Z`) **131.44**.
  - `ch5_shut_down_the_closure_satellite`: `dream_build` **125.25** < `single_upgrades[0]` (`KRANICH/60Z`) **126.59**.

#### [A2-7] `[Medium]` `_select_active_archetypes` gộp 4 slot thành `set`, làm biến mất Archetype khi dùng 2 món giống nhau
- **Vị trí:** `backend/optimizer.py:965-974`, `1006`, `1010`, `1012`
- **Nguyên nhân:** `all_unit_names = set(R_Arm) | set(L_Arm) | set(R_Back) | set(L_Back)` khử trùng lặp tên súng trước khi đếm `>= 2`. Kho có 1 cặp `VP-66LR` (trái+phải) và 1 cặp `P20MLT-04` (trái+phải) bị đếm là 1 súng EN và 1 tên lửa, làm tắt cả `energy_spec` và `missile_kite`.

#### [A2-8] `[Medium]` `_build_candidates` bỏ qua `allowed_leg_types` khi slot `legs` bị khóa
- **Vị trí:** `backend/optimizer.py:531-545`, `566-567`
- **Nguyên nhân:** Nhánh `if slot in locked:` chạy `continue` ở dòng 545 trước khi tới bộ lọc `allowed_leg_types` ở dòng 566. Khóa `BORNEMISSZA` với `leg_types=["Bipedal"]` vẫn trả về build Tank.

#### [A2-9] `[Medium]` Giới hạn `cur_bay_guns >= 1` ép mang súng vai yếu & `seen_set` không khử đối xứng Arm↔Back (dù `arms_load` không đối xứng!)
- **Vị trí:** `backend/optimizer.py:791-793`, `835-837`, `903-915`, `1439-1445`
- **Nguyên nhân:** (1) Cấm Weapon Bay trên `leftBack` nếu `rightBack` đã có súng tay khiến build buộc phải gắn tên lửa yếu trên vai thay vì cặp súng tay tốt hơn. (2) `seen_set` trong Beam Search không gộp cặp `(arm, back)`, nhưng `_build_signature` lại dùng `frozenset` coi hoán vị tay↔vai là giống hệt nhau — trong khi `arms_load` ở `stats.py:445` chỉ tính tay, nên đảo 1 súng nặng lên vai thực chất giúp giảm `arms_load` và thay đổi khả năng hợp lệ/Target Tracking!

#### [A2-10] `[Low/Medium]` Quét cặp `(core, generator)` cắt cứng tại `[:4]×[:4]`, loại mất backup `ENOutput` và Core cơ động/AP
- **Vị trí:** `backend/optimizer.py:1154-1174`, `1406-1412`
- **Nguyên nhân:** `sel["core"][:4]` chỉ chứa 2 Core `OutputAdj` + 2 Core `SupplyAdj`, đẩy `NACHTREIHER/40E`, `BASHO`, `TIAN-QIANG` xuống vị trí 4..9; `sel["generator"][:4]` cắt mất `YABA`/`VP-20D`/`NGI 000` ở vị trí 4..6.

---

### 2.4. Nhóm C (Agent 3): Hàm chấm điểm, Mission/Save Inference & Đồng bộ Frontend–Backend

#### [A3-1] `[High]` `score_build` và `_unit_quick_score` bỏ qua Preset chọn tay (`use_mission_preset=False`) khi đang chọn Mission
- **Vị trí:** `backend/optimizer.py:266-365`, `615-632`, `699-704`; `static/app.js:285-297`
- **Nguyên nhân:** Khi đang chọn một Mission mà người dùng bấm đổi thẻ Preset (ví dụ `pve_shield` hoặc `pve_boss`), UI đặt `use_mission_preset=False` nhưng giữ `mission_id`. `_select_active_archetypes` kiểm tra `if mission and use_mission_preset:` nên đổi sang archetype của Preset; nhưng `score_build` và `_unit_quick_score` rẽ nhánh `if mission:` trước `elif preset_id == ...`, bỏ qua hoàn toàn logic điểm của `pve_shield`/`pve_boss`/`pve_mission` (chỉ riêng `pve_tank` có check `not use_mission_preset` ở dòng 310).
- **Ví dụ kiểm chứng:** `optimize_builds(None, preset_id="pve_shield", mission_id="ch1_destroy_the_tester_ac", use_mission_preset=False, top_k=3)` trả về Top 3 không có món Pulse nào (`pulse_breaker` văng khỏi Top 3).

#### [A3-2] `[High]` `infer_mission_progress` nhận diện nhầm save Chapter 2 và NG+/NG++ thành Chapter 1 (`confidence: "high"`)
- **Vị trí:** `data/missions.json` (`save_mission_ids`), `backend/save_parser.py:291-393`
- **Nguyên nhân:**
  1. Chỉ **5 / 56** mission trong `missions.json` (`M01, M02, M03, M05, M06` đều ở Ch1) có `save_mission_ids`; 51 màn còn lại (từ `M04`, Ch2–Ch5, NG+/NG++) đều để `[]`. Do đó `max_cleared_ch <= 1`.
  2. Save ở Chapter 2 (`inferred_ch == 2`) đã clear Ch1 khiến điều kiện `inferred_ch <= max_cleared_ch + 1` (`2 <= 2`) đúng, nên Tier 1 đoán màn tiếp theo là `ch1_destroy_the_weaponized_mining_ship` (Ch1 M07) với `confidence: "high"`.
  3. Sang NG+/NG++, `MissionAchieve` giữ rank cũ của NG nên cờ `is_cleared` luôn True dù `MissionFlag == 0` ở vòng chơi mới.
  4. `_infer_chapter_from_inventory` không tách triệt để NG vs NG+/NG++: `IB-C03G: NGI 000` (clue của Ch1 NG++) map ngược về Ch1, `VE-60LCB` (clue của Ch3 NG+) map về Ch3, còn `BU-TT/A` là đồ khởi đầu lại làm clue cho Ch1 cuối (`Watchpoint`).
- **Ví dụ kiểm chứng:** `infer_mission_progress({2010:1, 7900:1, 7920:1, 7970:1, 7980:1}, {}, ch2_owned)` (đã có `ZIMMERMAN` + `SONGBIRDS`) trả về `detection_mode="save_flags", confidence="high", recommended_mission_id="ch1_destroy_the_weaponized_mining_ship", inferred_chapter=1`.

#### [A3-3] `[High]` Bất nhất phân loại Archetype giữa vòng tối ưu, `_infer_archetype_id` và `analyze_build` gây lệch điểm `baseline` tới ±13 điểm
- **Vị trí:** `backend/optimizer.py:320-325`, `366-391`, `1504-1517`, `1620-1657`; `backend/stats.py:736-751`
- **Nguyên nhân:** Build xuất ra giữ nguyên nhãn `archetype_id` của nhánh vòng lặp sinh ra nó (ví dụ `tetra_artillery` nhét thêm `KRANICH/60Z`, hoặc `melee_rush` nhét `KRANICH/60Z`), trong khi `baseline` gọi `_infer_archetype_id(baseline_stats)` (và đặt ngưỡng Pulse `>= 450` thay vì `>= 200`, đồng thời `missile_kite` đòi `primaryRangeBand in ("missile", "long")`). Khi nạp chính build Top #1..#5 làm `current_build`, điểm `baseline` nhảy ±10–13 điểm do đổi `archetype_id` trong `score_build`.
- **Ví dụ kiểm chứng:** Trên `ch1_attack_the_watchpoint`, Rank #5 (`tetra_artillery`) chấm `114.52`, đưa vào `current_build` bị `_infer_archetype_id` đổi thành `pulse_breaker` chấm `127.52` (**+13.00**); Rank #2 (`melee_rush`) chấm `128.73`, làm `baseline` chấm `118.73` (**-10.00**).

#### [A3-4] `[High]` Mất cân bằng chuẩn hóa `s_ap` và `s_en` trong `score_build` làm Tank đè các archetype khác và định giá sai Coral Gen
- **Vị trí:** `backend/optimizer.py:111-123`, `159`, `163-191`, `320-325`
- **Nguyên nhân:**
  1. `s_ap` (`effectiveAP / 16000`) không bị chặn trên, trải rộng từ `0.53` (Lightweight) đến `1.53–1.75` (Bornemissza), chênh `~1.0–1.22` đơn vị — lớn gấp ~4–5 lần biên độ thực tế của `s_spd` (`0.71–0.93`, thậm chí `FORTALEZA` đạt `s_spd = 0.932` > `FIRMEZA + ALULA` `0.913`). Điều này tạo lợi thế `+7..+10` điểm cho Tank, vượt cả mức phạt `preferred_archetypes` (`-0.10` vs `+0.06` = 16 điểm) trên nhiều màn.
  2. `Coral` `s_en` bị kẹt quanh `0.72–0.85` và phớt lờ `enSupplyEfficiency`/`fullRechargeTime` (dẫn tới `NGI 000` ở `0 EN dư` vẫn đạt `0.846` > `SAN-TAI` `0.806`), trong khi Gen thường đạt tới `1.14–1.35` khi dư EN lớn.
- **Ví dụ kiểm chứng:** Trên `pve_shield` (`ap=55, speed=70`), Tank `BORNEMISSZA` chiếm **#1** (`132.54`); trên `ch5_take_the_uninhabited_floating_city`, `tetra_artillery` chiếm **#1** (`107.23`) vượt cả 3 `preferred_archetypes`.

#### [A3-5] `[Medium]` `compute_shop_upgrades` chấm các phương án đổi part bằng `base_arch` cũ
- **Vị trí:** `backend/optimizer.py:1747-1756`, `1829`
- **Nguyên nhân:** Khi thử thay `legs` (ví dụ từ Biped `melee_rush` sang `BORNEMISSZA` Tank) hoặc thay vũ khí chính, `score_build` vẫn truyền `archetype_id=base_arch`, dẫn đến áp nhầm thưởng/phạt `preferred_archetypes` và rule archetype của lối chơi cũ.

#### [A3-6] `[Medium]` `_unit_quick_score` và Beam Search lệch pha với `score_build` ở 5 điểm
- **Vị trí:** `backend/optimizer.py:248`, `286-300`, `316-318`, `611-626`, `847-859`
- **Chi tiết:**
  1. `if u.get("_has_aoe"):` (dòng 622) bị thụt lề lồng vào bên trong `if ammo_importance == "high" or length == "long":` (dòng 619), khiến `aoe_bonus` bị bỏ qua hoàn toàn khi tìm kiếm vũ khí ở các màn ngắn/trung bình (như `ch1_escort_the_weaponized_mining_ship` có `aoe_bonus=0.08`).
  2. `shield_break_bonus` ở `_unit_quick_score` đòi `sh_b >= 0.08` và `pa >= 200`, bỏ qua các màn `0.02..0.07` và vũ khí PA `140..199` (`BU-TT/A` 147, `PFAU/66D` 187) mà `score_build` có thưởng.
  3. `_is_vertical_kinetic` bị `-140.0` vô điều kiện ở `_unit_quick_score` (cả màn ngoài trời), nhưng `score_build` không phạt.
  4. Beam Search chỉ nhìn `prev_units` phía trước (`rightArm → leftArm → rightBack → leftBack`), nên súng stagger cao ở vai không kích được cộng hưởng `+45.0` cho melee ở `leftArm`.
  5. `score_build` dòng 248 tính `non_melee_firearms = equippedUnitCount - meleeCount - homingWeaponCount`, không trừ `Shield` (khác `stats.py:862`).

#### [A3-7] `[Medium]` `_resolve_mission_context` xóa sạch `mission["weights"]` khi nhận `custom_weights` từng phần
- **Vị trí:** `backend/optimizer.py:1529-1532`, `126-140`
- **Nguyên nhân:** Truyền `custom_weights` một phần (ví dụ `{"ap": 100}`) vào `resolve_weights(eff_preset, base_w)` làm các key còn thiếu rơi về `PRESETS[eff_preset]["weights"]` thay vì giữ giá trị còn lại của `mission["weights"]`.

#### [A3-8] `[Medium]` Mất đồng bộ Expansion giữa Save `.sl2`, Demo, UI và `_pick_expansion`
- **Vị trí:** `backend/save_parser.py:38-50`, `180-213`; `static/app.js:163-169`, `382-407`, `532-540`; `backend/optimizer.py:484-503`
- **Nguyên nhân:** `save_parser.py` không đọc Expansion từ save nên mặc định `owned.expansion = []`; khi chuyển từ Save sang Demo, `syncManualExpansions()` `return` sớm còn `renderOsControls()` lại hiển thị checkbox của `localStorage` thay vì `data.owned.expansion`; `_pick_expansion` bỏ qua `mission` và để `pve_boss` ép `ASSAULT ARMOR` đè `TERMINAL ARMOR` của `tank_juggernaut`.

#### [A3-9] `[Medium]` Mất đồng bộ ràng buộc `Tank`/`Booster` và `leg_types` giữa Frontend và Backend
- **Vị trí:** `static/app.js:327-346`, `416-458`; `backend/optimizer.py:531-585`
- **Nguyên nhân:** Dropdown Lock `booster` trên UI thiếu lựa chọn `"(NOTHING)"` và cho phép khóa đồng thời Tank leg + Booster (gây lỗi rỗng); đổi `legTypes` trên UI không xóa `locked.legs` và backend cũng bỏ qua `allowed_leg_types` nếu `legs` bị khóa.

#### [A3-10] `[Medium/Low]` Mâu thuẫn chiến thuật trong `data/missions.json`
- **Vị trí:** `data/missions.json`
  - `M21` (`ch3_eliminate_the_enforcement_squads`) & `M30` (`ch3_destroy_the_ice_worm`): gắn tag `pulse_shield` và `shield_break_bonus > 0` (`0.07`, `0.05`) nhưng thiếu `"pulse_breaker"` trong `preferred_archetypes` (bị phạt `-0.10`).
  - `M12` & `M18`: gắn `"tight_corridor"` nhưng vẫn khuyến nghị `"missile_kite"` + `vertical_bonus: 0.07`; `M21`, `M39`, `M48-NG2` gắn đồng thời `"open_sky"` và `"tight_corridor"`.
  - `M43` (`ch5_breach_the_karman_line`): `tactical_summary` ghi EN vô hạn nhưng `weights.en = 40`.
  - `M07` & `M31`: `boss.damage_profile = "energy_explosive"` nhưng `defense_bias.explosive` chỉ `0.15–0.20`; `M49-NG2` đặt `length = "medium"` nhưng `ammo_importance = "high"`.

#### [A3-11] `[Low]` Bù `+6.0` `lock_boosted` trong `pve_auto` tạo thiên lệch bất đối xứng giữa các archetype cùng dùng part đã khóa
- **Vị trí:** `backend/optimizer.py:930-953`, `1654-1656`
- **Nguyên nhân:** Khi khóa `HI-16: GU-Q1` ở `pve_auto`, `pulse_breaker` và `energy_spec` nhận `+6.0` còn `melee_rush` (dù cũng cầm `HI-16: GU-Q1`) không nhận.

---

## Phần 3: Đề xuất Cải thiện & Nâng cao Năng lực Tạo Build

Để xử lý triệt để 29 vấn đề trên và nâng tầm chất lượng phối đồ của app, lộ trình cải thiện được chia thành **3 đợt ưu tiên**:

### Đợt 1 (P0): Vá các lỗi chặn tìm kiếm & sai số liệu gốc
1. **Fix Weapon Bay & Lock trong `_build_candidates` (`A2-1`, `A2-8`, `A3-9`):** Luôn cho phép `"(NOTHING)"` trong cặp Weapon Bay chưa khóa khi có `weapon_bay=True`; kiểm tra `allowed_leg_types` nhất quán cả khi `legs` bị khóa (hoặc trả thông báo xung đột rõ ràng).
2. **Fix Budget & Capacity trong `_generate_weapon_loadouts` (`A2-2`, `A2-3`):**
   - Bổ sung `arms_weight_cap = max(ArmsLoadLimit)` trong `_estimate_capacity_budget` và ràng buộc tổng khối lượng `(rightArm + leftArm)` trong Beam Search.
   - Trừ trước `Weight` và `ENLoad` của tất cả các slot vũ khí bị khóa ở phía sau (`idx_locked > idx`) ngay trước khi mở rộng nhánh beam.
3. **Fix Pool Generator & Recovery (`A2-4`, `A2-5`):**
   - Giữ lại Generator nhẹ nhất (`Weight` thấp nhất) trong `gens_picked` của `_select_frame_inner_for_weapons` (cứu trường hợp `VP-20S`/`JOSO` trên `NACHTREIHER`).
   - Trong feasibility recovery loop (`_optimize_frame_for_weapons`), lặp qua các Head/Arms `ENLoad` thấp nhất chứ không khóa chết vào `heads_light[0]`.
4. **Fix Derived Stats vũ khí (`A1-1`, `A1-2`, `A1-4`, `A1-8`):**
   - Sửa lỗi chia `MagazineRounds / bullet_group` cho vũ khí deploy/turret (`VP-60LT`); bổ sung ước lượng heat/cooldown hợp lý cho Orbit thiếu `ATKHeatBuildup` (`ORBT`, `HUXLEY`).
   - Tách `44-143 HMMR` khỏi nhóm `lungingMeleeCount` (đặt cờ melee không lao chém hoặc xếp vào `_is_ranged_melee`/nhóm riêng) và sửa thông báo sai `Tank Melee Thrust = 0`.
   - Chuẩn hóa lại `_is_low_ammo` dựa trên tổng số phát bắn hiệu dụng thay vì chia mù cho `ChgAmmoConsumption` khi súng có chế độ bắn thường hiệu quả.

### Đợt 2 (P1): Đồng bộ Chấm điểm, Phân loại Archetype & Shop Upgrades
1. **Một nguồn chân lý cho Archetype (`A1-5`, `A3-3`, `A3-5`):**
   - Hợp nhất logic phân loại giữa `_infer_archetype_id` và `analyze_build` (thống nhất ngưỡng PA `>= 200`, thứ tự ưu tiên EN Spec / Melee / Tank / Tetra / Missile, nhận diện `missile_kite` dựa theo số homing + phong cách thay vì chỉ `primaryRangeBand`).
   - Chấm điểm build cuối và mọi thử nghiệm trong `compute_shop_upgrades` bằng archetype thực tế của chính cấu hình build đó (hoặc tách điểm bản sắc khỏi `baseline` đối xứng), loại bỏ hoàn toàn độ lệch ±13 điểm.
2. **Đồng bộ `_unit_quick_score` ↔ `score_build` & sửa `dream_build` (`A2-6`, `A3-1`, `A3-6`, `A3-7`):**
   - Tách `if u.get("_has_aoe"):` ra ngoài nhánh `ammo_importance == "high"` ở `_unit_quick_score`.
   - Khi Beam Search đã có 1 vũ khí PA `>= 200` (hoặc đạt mức cao nhất có thể), không cộng dồn tuyến tính toàn bộ `shield_break_bonus` vào slot vai thứ hai (giảm hoặc dùng phần dư `maxPAInterference`), tránh `dream_build` thua `single_upgrades[0]`.
   - Sửa `score_build` & `_unit_quick_score` tôn trọng `use_mission_preset=False` (dùng logic preset người dùng chọn khi tắt mission preset) và truyền `mission["weights"]` làm base trong `_resolve_mission_context` khi có partial `custom_weights`.
   - Sửa dòng 248 `non_melee_firearms` loại trừ Shield và bổ sung kiểm tra `MissileLockCorrection` + `LongRangeAssist` trong `analyze_build` (`A1-3`).
3. **Tái cân bằng thang điểm `s_ap` và `s_en` (`A3-4`):**
   - Áp đường cong giảm dần (diminishing returns / soft cap hoặc tái chuẩn hóa theo biên độ thực `max-min`) cho `s_ap` và `s_en` thường, đồng thời chuẩn hóa `Coral` `s_en` để phản ánh đúng giá trị thực chiến mà không làm `BORNEMISSZA` Tank áp đảo mọi preset tốc độ/phá khiên hay các màn bay cao.

### Đợt 3 (P2): Nâng cao Search Intelligence, Mission & UX
1. **Nâng cấp thuật toán tìm kiếm (`A2-7`, `A2-9`, `A2-10`):**
   - Đếm đa dạng vũ khí theo **số lượng slot** hỗ trợ thay vì `set` (giữ được `energy_spec`/`missile_kite` khi dual-wield cùng 1 súng).
   - Nới quy tắc `cur_bay_guns` thông minh hơn (chỉ ưu tiên vai khi vai có part chất lượng) và xem xét tác động thực sự của hoán đổi Arm↔Back lên `arms_load` / `targetTracking` trong `_build_signature` hoặc chuẩn hóa vị trí nhẹ hơn lên tay.
   - Mở rộng joint scan `(core, generator)` sang tập đại diện đa mục tiêu (kể cả `ENOutput` backup và Core nhẹ/AP) hoặc chạy beam search 2 chiều (chấm lại top weapon candidates sau khi có ước lượng Frame sơ bộ).
2. **Nâng cấp Mission Inference & Dữ liệu (`A3-2`, `A3-10`):**
   - Sửa điều kiện Tier 1 của `infer_mission_progress`: chỉ khóa Tier 1 khi `save_mission_ids` thực sự bao phủ được chương tương ứng với `inferred_ch` (tránh Ch2/NG+ bị kẹt về Ch1 `confidence: "high"`), tách `clue_parts` theo NG vs NG+/NG++ và loại bỏ starter part (`BU-TT/A`) khỏi `clue_parts`.
   - Làm sạch mâu thuẫn trong `data/missions.json` (`M07`, `M12`, `M18`, `M21`, `M30`, `M31`, `M39`, `M43`, `M48-NG2`, `M49-NG2`) và bổ sung dần `save_mission_ids` cho Ch2–Ch5.
3. **Đồng bộ Frontend–Backend (`A3-8`, `A3-9`, `A1-6`, `A1-7`):**
   - Cho phép chọn `"(NOTHING)"` ở lock Booster trên UI, tự gỡ lock `legs` không hợp lệ khi bỏ tick `legTypes`, sửa hiển thị Expansion khi chuyển qua lại giữa Save và Demo, và sửa nhãn `weightClass` cho Tank 75k–80k.

---

## Phần 4: Trạng thái Triển khai (Phương án 3 — Hoàn tất)

- **Đã sửa trực tiếp:**
  - `backend/stats.py`: `A1-1` (`VP-60LT` `group_mag` + `pve_hit_factor=0.4`), `A1-2` (`ORBT`/`HUXLEY` cooldown uptime), `A1-3` (FCS `MissileLockCorrection` trên build lai + `LongRangeAssist`), `A1-4` (`44-143 HMMR` tách `_is_lunging_melee` + sửa mô tả cảnh báo Tank), `A1-5` / `A3-3` (hàm chuẩn duy nhất `classify_archetype`), `A1-6` (Tank 75k–80k không gắn nhãn `Deadweight`), `A1-7` (cảnh báo build 0 vũ khí + `ValueError` khi Unit lạ), `A1-8` (`_is_low_ammo`), bổ sung `shieldCount` / `verticalKineticCount`.
  - `backend/optimizer.py`: `A2-1` (Weapon Bay `"(NOTHING)"`), `A2-2` (`ArmsLoadLimit` trong `_estimate_capacity_budget` & Beam Search), `A2-3` (giữ chỗ Weight/EN/ArmsLoad cho slot khóa phía sau), `A2-4` (giữ Generator nhẹ `VP-20S`/`JOSO`), `A2-5` (recovery lặp qua Head/Arms EN thấp), `A2-6` (tính marginal PA bonus trong Beam Search để không nhồi 2 `KRANICH/60Z`), `A2-7` (đếm dual-wield theo bên Trái/Phải), `A2-8` (`locked legs` tuân thủ `allowed_leg_types`), `A2-9` (nới `cur_bay_guns` khi thiếu vũ khí vai + khử trùng lặp hoán vị Trái/Phải ở `seen_set`), `A2-10` (mở rộng joint scan `(core, generator)` đa mục tiêu), `A3-1` (tôn trọng `use_mission_preset=False`), `A3-3` / `A3-5` / `A3-11` (`eval_build`, `optimize_builds`, `compute_shop_upgrades` dùng chung `classify_archetype`, bỏ offset `+6.0` bất đối xứng), `A3-4` (soft-cap `s_ap` / `s_en` + cân bằng `Coral`), `A3-6` (tách `aoe_bonus` ra ngoài nhánh `ammo_importance=="high"`, ngưỡng PA `>= 140`, `tight_corridor` phạt `verticalKineticCount`, synergy đối xứng trong beam, trừ `shieldCount` khỏi `non_melee_firearms`), `A3-7` (giữ `mission["weights"]` khi nhận partial `custom_weights`), `A3-8` (`_pick_expansion` ưu tiên `TERMINAL ARMOR` cho Tank và `ASSAULT ARMOR` cho màn khiên dày), và bổ sung scale phạt `isDeadweight` theo trọng số `speed`.
  - `backend/save_parser.py`: `A3-2` (chỉ dùng Tier 1 `save_flags` khi `save_mission_ids` bao phủ đúng chương, sắp xếp `cleared_sorted`, bỏ qua starter/NG+ clue parts).
  - `data/missions.json`: `A3-10` (làm sạch `M07`, `M12`, `M18`, `M21`, `M30`, `M31`, `M39`, `M43`, `M48-NG2`, `M49-NG2`; `validate_missions_catalog()` = `[]`).
  - `static/app.js`: `A3-8` / `A3-9` (đồng bộ Expansion trên Demo, thêm `"(NOTHING)"` cho lock Booster khi có Tank, tự gỡ lock mâu thuẫn khi đổi `legTypes`/`legs`/`booster`; `node --check` OK).
  - `tests/test_core.py`: thêm 3 nhóm regression test (`TestLogicAuditRegressions`) bao phủ các lỗi kiểm toán.
- **Kết quả kiểm chứng:**
  - `python -m unittest discover -s tests -v`: **57/57 OK** (52.3s).
  - Quét toàn bộ 56 mission (`midgame` demo): **`dream_build < owned_best`: 0/56**; `dream_build < single_upgrades[0]`: còn 1 trường hợp có chủ đích (`ch3_eliminate_honest_brute`, nâng cấp `44-143 HMMR` lên `energy_spec`).
  - Độ lệch điểm `baseline` so với chính build trả về: **`0.00`** trên mọi test kiểm tra (`pve_auto`, `ch1_attack_the_watchpoint`, `ch3_eliminate_vvii`).
  - Thời gian chạy full catalog 231 parts (`pve_auto`): **~0.86s** (dưới ngưỡng 1.5s).

### Bổ sung hoàn thiện sau vòng review
- **`_canonicalize_bay_arms` (`backend/optimizer.py`):** Tự động hoán đổi vũ khí nặng từ tay lên vai khi bật `weapon_bay` và cặp slot không bị khóa, giúp giảm `arms_load` mà không làm trùng lặp beam search.
- **`bay_cap` thông minh (`backend/optimizer.py`):** Không đếm vũ khí `_is_low_pve_utility` hoặc `_is_vertical_kinetic` (trên màn `tight_corridor`) vào `dedicated_back_cnt`.
- **Đồng bộ `low_ammo` màn `medium` & bất biến `dream_build` (`backend/optimizer.py`):** Thêm phạt cộng dồn `-35.0` trong beam search khi gắn ≥ 2 món ít đạn trên màn `ammo_importance == "medium"`, gỡ phạt cứng `-55.0` cho `Plasma Thrower` (`44-143 HMMR`) trong `energy_spec`, và đảm bảo `compute_shop_upgrades` tự nâng cấp `dream_build` lên `best_single` nếu phương án mua 1 món đơn lẻ đạt điểm cao hơn.
- **Kiểm chứng bổ sung:**
  - `python -m unittest discover -s tests -v`: **58/58 OK** (54.1s).
  - Quét 56 mission trên `chapter1`, `midgame` và file save `AC60000.sl2` thực tế (40 parts): `dream_build < owned_best` = **0/56** trên cả 3 kho; `dream_build < single_upgrades[0]` = **0/56** (đã bảo đảm bằng bất biến `best_single`).
  - Kiểm thử E2E trình duyệt trực tiếp trên `http://127.0.0.1:18765`: **6/6 PASS**, 0 lỗi JS console (tải save tự động, đồng bộ Expansion Demo, auto-clear khóa Tank/Booster và `legTypes`, override Preset trên Mission, tab Nâng cấp).
- **Giới hạn dữ liệu gốc còn lại (không tự suy diễn):** `save_mission_ids` cho 51/56 nhiệm vụ (ngoài 5 màn Ch1 đã xác thực), thứ tự byte của `OsReinforce` và Expansion trong `.sl2`, `ATKHeatBuildup` của `ORBT`/`HUXLEY` trong `parts_data.json`, và giá COAM / điều kiện mở bán Shop.
