# Thiết kế: Nâng cao Chất lượng Tạo Build & Tối ưu Tìm kiếm (Phương án 2)

**Ngày:** 2026-12-21  
**Trạng thái:** Chờ duyệt thiết kế  
**Phạm vi:** `backend/stats.py`, `backend/optimizer.py`, `tests/test_core.py`

---

## 1. Mục tiêu & Lý do (Intent & Why)

Hệ thống tạo build hiện tại (`backend/optimizer.py` + `backend/stats.py`) đã có kiến trúc 2 pha theo 7 archetype PvE và nhận diện theo từng Mission, nhưng khi chạy thực tế trên kho full 231 parts và các kho demo cho thấy 3 nhóm vấn đề cốt lõi:
1. **Lệch dải tầm & chọn sai FCS:** Vũ khí không có `IdealRange` (Bazooka, Grenade, Spread Bazooka, Pulse Gun/Cannon, Plasma) dùng `EffectiveRange` (430–940m, vốn là tầm đạn tự hủy) làm tầm chiến đấu, khiến `MORLEY`, `KRANICH/60Z`, `JVLN ALPHA` bị xếp vào nhóm `long` và kéo theo FCS tầm xa `VE-21A`. Đồng thời trọng số `rangeSynergy` quá nhỏ (`0.28`) so với tiết kiệm EN Load trên `s_en`, dẫn đến FCS khởi đầu yếu `FCS-G1/P01` thắng `OCELLUS` / `ABBOT` / `TALBOT` trên nhiều build cận chiến.
2. **Thiên lệch chỉ số lý thuyết của một số vũ khí & rò rỉ bản sắc Archetype:** Vũ khí có `RapidFire = None` và `HomingLockTime` dài (như `BML-G3/P05ACT-02` lock 2.8s, `EL-PW-01 TRUENO` lock 4.2s) không cộng `HomingLockTime` vào chu kỳ bắn, làm DPS/IPS lý thuyết bị thổi phồng 59–100%. Bên cạnh đó, `44-143 HMMR` được miễn trừ phạt melee ở `tetra_artillery`, `missile_kite` vẫn cầm được pháo khựng `JVLN ALPHA`, còn ở `pve_shield` / `pve_tank` một số archetype khác dễ lấn mất vị trí #1.
3. **Điểm mù của tìm kiếm 2 pha & Coordinate Ascent 1-slot:** Beam Search 4 vũ khí không xét ngân sách Weight/EN thực tế của kho đồ; bước ghép Frame chỉ thử `legs[:3]` và tối ưu từng slot đơn lẻ nên dễ kẹt cực trị cục bộ khi cần đổi đồng thời cặp `(core, generator)` (ví dụ Core `GeneratorOutputAdj` cao để nuôi `VE-20B/C` hoặc `GeneratorSupplyAdj` cao cho Coral Generator).

Mục tiêu là giải quyết cả 3 nhóm vấn đề trên theo **Phương án 2**: hiệu chỉnh mô hình thông số thực chiến + nâng cấp tìm kiếm có nhận thức tải trọng/EN và tối ưu cặp `(core, generator)` + mở rộng lựa chọn `legs`, giữ nguyên kiến trúc gọn và thời gian phản hồi nhanh.

---

## 2. Goals, Non-goals & Anti-goals

### Goals
- Vũ khí được phân loại tầm tác chiến thực tế (`close` / `mid` / `long` / `missile` / `melee`) và FCS được chọn khớp dải tầm chiến đấu của bộ vũ khí.
- Tính chu kỳ bắn tên lửa/vũ khí có `HomingLockTime` chính xác hơn trong `_add_unit_derived_stats`, tránh thổi phồng DPS/IPS cho tên lửa lock chậm.
- Giữ đúng bản sắc từng archetype (`missile_kite` cơ động không mang pháo hard-stance, `tetra_artillery` không chọn roi cận chiến `44-143 HMMR`, `pulse_breaker` giữ vai trò chủ đạo ở `pve_shield`, `tank_juggernaut` nổi bật ở `pve_tank`).
- Beam Search vũ khí biết ngân sách tải trọng/EN của kho đồ hiện tại; pha ghép Frame tối ưu theo cặp `(core, generator)` và mở rộng `legs[:5]`.
- Toàn bộ 49 test hiện tại tiếp tục pass (hoặc được cập nhật có chủ đích nếu liên quan đến thông số mới) và bổ sung test cho các tình huống thực chiến mới.

### Non-goals
- Không viết lại thành tìm kiếm đồng thời 11 slot (Evolutionary/Genetic/MIP) hay thêm thư viện giải tối ưu ngoài.
- Không thay đổi cấu trúc dữ liệu gốc `data/parts_data.json` hay `data/missions.json` (trừ khi phát hiện thiếu dữ liệu rõ ràng, mọi suy diễn đặt trong logic Python).
- Không thay đổi giao diện frontend (`static/`) hay schema API (`/api/optimize`, `/api/upgrades`).

### Anti-goals
- **Không chậm hóa API quá mức:** Thời gian chạy `optimize_builds(owned=None, preset_id="pve_auto")` trên full 231 parts phải giữ xấp xỉ ≤ 1.2 giây (hiện tại ~850 ms), không mở rộng vòng lặp tổ hợp thiếu kiểm soát.
- **Không làm hỏng các trường hợp khóa tay (user locks):** Khi người dùng tự khóa part trái với archetype (vd khóa `JVLN ALPHA` trên build nhẹ hoặc khóa `VE-20B` với vũ khí không phải Energy), build vẫn phải tối ưu hợp lệ thay vì bị lọc rỗng hoặc báo lỗi.
- **Không dùng danh sách tên part hardcode tràn lan:** Ưu tiên xử lý theo `Description`, `WeaponType`, `IdealRange`, `BlastRadius`, `HomingLockTime`, và các thuộc tính sẵn có trong `parts_data.json`.

---

## 3. Ràng buộc kỹ thuật (Constraints)

- **Tuân thủ cơ chế AC6 patch 1.09:** Không sửa các công thức nền đã khớp game trong `compute_ac_stats` (Weight breakpoints, Overweight, EN Output = `floor(ENOutput * 0.01 * CoreOutputAdj)`, Supply Efficiency, OS Tuning, Melee/EN Firearm Spec).
- **Tính tất định (Deterministic):** Cùng input luôn trả về cùng Top K build theo thứ tự điểm giảm dần.
- **Tương thích `compute_shop_upgrades`:** `compute_shop_upgrades` gọi `optimize_builds` và `score_build` trực tiếp, nên mọi điều chỉnh trong `score_build` phải đảm bảo tính nhất quán giữa `owned_best`, `single_upgrades`, `dream_build`, và `baseline`.

---

## 4. Các phương án đã cân nhắc (Approaches)

1. **Phương án 1 — Chỉ sửa mô hình thông số & hàm chấm điểm (`stats.py` + `score_build`):** Gọn nhất, giữ nguyên bộ tìm kiếm, nhưng không giải quyết được tình trạng chọn vũ khí vượt khả năng gánh của kho early/mid-game và điểm kẹt cục bộ của cặp `(core, generator)`.
2. **Phương án 2 — Sửa mô hình thực chiến + Nâng cấp tìm kiếm ghép cặp `Core/Gen/Legs` *(Đã chọn)*:** Kết hợp sửa phân loại tầm/FCS/lock-time với Beam Search nhận thức ngân sách Weight/EN và tối ưu cặp `(core, generator)` trên `legs[:5]`. Giải quyết tận gốc cả chất lượng phối đồ lẫn khả năng tìm kiếm trong ngân sách thời gian ~1s.
3. **Phương án 3 — Viết lại Joint Search / Evolutionary 11 slot:** Tìm kiếm rộng nhất nhưng mất tính tất định, tăng độ phức tạp và dễ vượt ngưỡng thời gian phản hồi.

---

## 5. Kiến trúc & Chi tiết thiết kế

### 5.1. Hiệu chỉnh thông số dẫn xuất vũ khí (`backend/stats.py`)

1. **Chu kỳ & hiệu suất thực tế cho vũ khí Homing khi `RapidFire` rỗng (`_add_unit_derived_stats`):**
   - Trong nhánh `elif not math.isnan(reload_time) and reload_time > 0` (vũ khí bắn theo loạt dựa trên `ReloadTime` như tên lửa): cộng thêm thời gian khóa mục tiêu vào chu kỳ bắn:
     $$\text{cycle} = \text{reload\_time} + (\text{lock\_time nếu hợp lệ else } 0) + (\text{lock\_delay nếu hợp lệ else } 0)$$
     rồi tính `dps = atk / cycle`, `ips = imp / cycle`, `acc_ips = acc / cycle`.
   - Áp hệ số tin cậy PvE (`0.72`) cho `Description == "Active Homing Missile Launcher"` và (`0.75`) cho `Description == "Cluster Missile Launcher"` (tương tự cơ chế giảm `0.5` hiện có cho `Napalm/Pulse Shield/Jamming Bomb Launcher`), phản ánh tỷ lệ trượt thực tế trước mục tiêu cơ động.

2. **Tầm tác chiến thực (`_range` & `_range_band`) cho vũ khí không có `IdealRange`:**
   - Khi `u.get("IdealRange")` có giá trị: giữ nguyên `_range = float(u["IdealRange"])`.
   - Khi `IdealRange` là `None` (và không phải shield/melee/homing): thay vì lấy trực tiếp `EffectiveRange` (vốn là tầm tự hủy 430–940m), ánh xạ qua bảng tầm tác chiến thực tế theo `Description` (có fallback `min(float(u.get("EffectiveRange") or 200.0), 230.0)` nếu `Description` lạ hoặc `EffectiveRange` rỗng), đồng thời bỏ nhánh ép cứng `desc in ("Plasma Cannon", "Stun Needle Launcher", "Detonating Bazooka", "Grenade Launcher")` thành `"long"` để `Stun Needle Launcher` có `IdealRange >= 260` vẫn tự nhiên vào `"long"` còn Bazooka/Grenade/Plasma Cannon đi theo bảng tầm tác chiến:
     - Nhóm cận chiến (`close`, < 140m): `Pulse Shield Launcher` (80), `Explosive Thrower` (110), `Flamethrower` (115), `Pulse Gun` (130), `Pulse Cannon` (135).
     - Nhóm tầm gần–trung (`mid`, 140–255m): `Spread Bazooka` (với `BlastRadius <= 40` như `SB-033M MORLEY` dùng `135`, còn `EARSHOT` dùng `200`), `Bazooka` (190), `Detonating Bazooka` (210), `Grenade Launcher` (200), `Grenade Cannon` (210), `Plasma Rifle` (200), `Napalm Bomb Launcher` (170), `Stun Bomb Launcher` (180), `Multi Energy Rifle` (220), `Coral Rifle` (230), `Plasma Cannon` (250).
   - Nhờ giữ `_range` phản ánh đúng tầm đánh thực tế, cả `_range_band` lẫn phần tính FCS `rangeSynergy` trong `compute_ac_stats` (`<140` Close, `140..259` Medium, `>=260` Long) đều tự động khớp với FCS tương ứng mà không cần rẽ nhánh riêng.

### 5.2. Hiệu chỉnh chấm điểm thực chiến & bản sắc (`backend/optimizer.py`)

1. **Tăng ảnh hưởng của FCS `rangeSynergy` và `targetTracking` trong `score_build`:**
   - Điều chỉnh công thức nhân sát thương từ:
     `synergy = 0.72 + 0.28 * min(1.15, stats["rangeSynergy"])`
     `track_factor = 0.85 + 0.15 * min(1.2, stats["targetTracking"] / 100.0)`
     lên mức phản ánh đúng thực chiến:
     `synergy = 0.52 + 0.48 * min(1.15, stats["rangeSynergy"])`
     `track_factor = 0.78 + 0.22 * min(1.2, stats["targetTracking"] / 100.0)`
   - Bổ sung mức phạt rõ ràng khi `non_melee_firearms >= 1` nhưng `rangeSynergy < 0.90` (tương ứng FCS lệch dải tầm chính của vũ khí như mang `FCS-G1/P01` hoặc `VE-21A` cho súng cận chiến): trừ thêm `0.06 * ((0.90 - rangeSynergy) / 0.10)` (tối đa `0.09`), đồng thời giữ tương thích với `analyze_build`.

2. **Chặt chẽ bản sắc Archetype & Preset:**
   - `ARCHETYPES["missile_kite"]["max_hard_stance"] = 0` và trong `fits_archetype_identity` yêu cầu `missile_kite` không chứa vũ khí `_has_hard_stance` (trừ khi người dùng khóa cứng ở slot đó).
   - Trong `_unit_quick_score` (nhánh `tetra_artillery`): bỏ ngoại lệ `and desc != "Plasma Thrower"`, đồng thời trong `score_build` giữ phạt nhẹ nếu `tetra_artillery` mang bất kỳ vũ khí melee tầm ngắn nào (`_is_melee and not _is_ranged_melee`), giúp Tetrapod Hover ưu tiên pháo/súng tầm trung-xa.
   - Trong `score_build` khi `preset_id == "pve_tank"` (và không bị mission ghi đè `use_mission_preset=True`): tăng ưu tiên `tank_juggernaut` (`+0.06` nếu `archetype_id == "tank_juggernaut"`) và chỉ giữ `+0.10` cho `is_tank` (thay vì `+0.14` cào bằng cho cả `energy_spec` gắn chân Tank), giúp `tank_juggernaut` dẫn đầu đúng nghĩa preset.
   - Trong `score_build` khi `preset_id == "pve_shield"` (khi không có `mission`): nếu `archetype_id == "pulse_breaker"` và `maxPAInterference >= 200` cộng `+0.05` để đại diện chuyên phá khiên đứng vững nhóm đầu; giảm bớt lợi thế của `melee_rush` kẹp súng Pulse phụ khi đối chiếu với `pulse_breaker`.

### 5.3. Beam Search nhận thức ngân sách & Tối ưu cặp `(Core, Generator)` (`backend/optimizer.py`)

1. **Ngân sách Weight/EN cho `_generate_weapon_loadouts`:**
   - Tính hàm trợ giúp nhẹ `_estimate_capacity_budget(cands, archetype_id)` trước khi Beam Search:
     - Lấy nhóm chân phù hợp `arch_legs` trong `cands["legs"]` để xác định `max_leg_load` (và `max_total_weight_cap = max_leg_load + min_leg_weight`), đồng thời lấy trọng lượng tối thiểu của Frame + Inner (`min_non_unit_weight`, `min_non_unit_en`).
     - Tính `max_en_output = max(floor(g.ENOutput * 0.01 * max_core_out_adj))` trên `cands["generator"]` và `cands["core"]`.
     - Suy ra `weapon_weight_cap = max_total_weight_cap - min_non_unit_weight` và `weapon_en_cap = max_en_output - min_non_unit_en`.
   - Trong vòng lặp Beam Search (chỉ áp dụng khi `!is_locked_slot`):
     - Nếu `acc_weight > weapon_weight_cap` hoặc `acc_en > weapon_en_cap`: loại nhánh (trừ trường hợp không còn nhánh hợp lệ nào ở bước fallback).
     - Với archetype cơ động (`melee_rush`, `missile_kite`, `mid_kinetic`), nếu ước lượng tổng trọng lượng `acc_weight + min_non_unit_weight > 75000`, trừ điểm nhẹ tỷ lệ theo mức vượt (thay cho ngưỡng phạt chung chung theo từng món lẻ) để tránh rơi vào vùng Deadweight hoặc ép sang chân quá nặng.

2. **Mở rộng `legs` & Tối ưu cặp `(core, generator)` trong `_optimize_frame_for_weapons`:**
   - Mở rộng vòng lặp chân từ `sel["legs"][:3]` lên `sel["legs"][:5]`, bảo đảm `sel["legs"]` giữ được tối đa 5 đôi chân đa dạng theo cả điểm archetype lẫn khả năng gánh tải nhẹ/nặng.
   - Xây dựng danh sách cặp seed `(core, generator)` đa dạng tối đa **6 cặp** cho mỗi đôi chân (dedup theo `(core, gen)`):
     - Các generator top đầu trong `sel["generator"][:3]` ghép với `_matching_core_for_gen(gen, sel["core"])`.
     - `gens_out[0]` (EN Output cao nhất) ghép với `cores_out[0]` (Core Output Adj cao nhất) — giải cứu các loadout nặng EN.
     - Nếu `wp["en_ratio"] >= 0.35`, thêm cặp `(cores_out[0], best_en_spec_gen)` nếu chưa có (để nuôi được `VE-20B/C`).
     - Nếu có Coral generator trong `sel["generator"]`, ghép cùng Core có `GeneratorSupplyAdj` cao nhất.
   - Trong vòng Coordinate Ascent:
     - Giữ 2 lượt tối ưu đơn slot như hiện tại, nhưng ở cuối lượt 1 (hoặc trong hàm tối ưu), bổ sung **1 bước quét cặp `(core, generator)`** trên top `sel["core"][:4] x sel["generator"][:4]` (tối đa 16 phép tính `compute_ac_stats` nhẹ cho mỗi build nền đã hợp lệ) để nhảy thoát khỏi cực trị cục bộ giữa OutputAdj/SupplyAdj và ENOutput/ENFirearmSpec.
   - Giới hạn an toàn hiệu năng: không đánh giá trùng cặp `(core, generator)` đã đi qua ở cùng `(leg, booster)` bằng cache chữ ký nhỏ, giữ tổng thời gian chạy `optimize_builds` trên full catalog khoảng ~1s.

---

## 6. Phần để lại cho bước lập kế hoạch & kiểm chứng (Left to the Builder)

- Tinh chỉnh chính xác các hằng số phạt/thưởng trong `score_build` và hệ số `Active Homing` qua benchmark thực tế trên 3 kho Demo (`chapter1`, `midgame`, `full`) và 5+ Mission đại diện (`ch1_attack_the_watchpoint`, `ch3_destroy_the_ice_worm`, `ch4_intercept_the_redguns`, `ch4_reach_the_coral_convergence`, `ch5_bring_down_the_xylem`).
- Đo thời gian chạy `optimize_builds(owned=None, preset_id="pve_auto")` trước và sau thay đổi để bảo đảm không vượt ngưỡng ~1.2s.
- Viết thêm unit tests trong `tests/test_core.py` kiểm chứng:
  - Phân loại tầm bắn & chọn FCS đúng (`KRANICH/60Z`, `SB-033M MORLEY`, `SG-026 HALDEMAN` không chọn `VE-21A` hay `FCS-G1/P01`).
  - Chu kỳ `HomingLockTime` ngăn `BML-G3/P05ACT-02` chiếm toàn bộ slot vai.
  - `missile_kite` không gắn pháo hard-stance; `tetra_artillery` không chọn `44-143 HMMR`; `pve_tank` ưu tiên `tank_juggernaut`; `pve_shield` ưu tiên `pulse_breaker`.
  - Tối ưu cặp `(core, generator)` tìm được tổ hợp `VE-20B/C + Core Output Adj cao` mà 1-slot coordinate ascent dễ bỏ sót.
