# Thiết kế: Nhận diện & Phân tích Build theo Nhiệm vụ (Mission-Aware Build Advisor)

**Ngày:** 2026-12-21  
**Trạng thái:** Chờ duyệt thiết kế  
**Phạm vi:** Dự án `ac6-optimizer` (`backend/`, `data/`, `static/`, `tests/`)

---

## 1. Mục tiêu & Lý do (Intent & Why)

Hiện tại `ac6-optimizer` tối ưu build dựa trên 5 preset PvE tổng quát (`pve_auto`, `pve_boss`, `pve_mission`, `pve_tank`, `pve_shield`) và 7 archetype trong `backend/optimizer.py`. Người chơi phải tự đoán màn sắp đánh cần ưu tiên AP, Speed, Stagger, lượng đạn hay phá Pulse Shield rồi tự chọn preset hoặc kéo 6 thanh trượt trọng số.

Tính năng mới bổ sung lớp hiểu biết theo từng nhiệm vụ cốt truyện của **Armored Core VI: Fires of Rubicon**:
1. Tự nhận diện nhiệm vụ tiếp theo từ file save `AC60000.sl2` (hoặc suy đoán mốc tiến độ từ kho parts nếu save chưa đủ cờ định danh), đồng thời luôn cho phép người dùng tự chọn bất kỳ nhiệm vụ nào theo Chapter.
2. Hiển thị tóm tắt đặc điểm chiến thuật của màn (kẻ địch, địa hình, boss, độ dài, lưu ý trang bị đặc biệt).
3. Từ đặc điểm đó, tự động điều chỉnh cách chấm điểm, chọn archetype phù hợp và xuất **Top 5 lối build tối ưu** kèm giải thích cụ thể vì sao từng build hợp với màn này.

---

## 2. Goals, Non-goals & Anti-goals

### Goals
- Có cơ sở dữ liệu chiến thuật (`data/missions.json`) bao phủ toàn bộ các nhiệm vụ cốt truyện AC6 (Chapter 1–5, bao gồm các nhánh Decision và NG+/NG++).
- `backend/save_parser.py` đọc thêm các section tiến trình trong `AC60000.sl2` (chỉ đọc) và suy ra màn gợi ý tiếp theo + danh sách các màn đang mở / khả dĩ, có fallback an toàn bằng kho parts (`EquipData`).
- `backend/optimizer.py` hỗ trợ tối ưu và phân tích nâng cấp (`optimize_builds`, `compute_shop_upgrades`) theo ngữ cảnh nhiệm vụ, tính đến: loại kẻ địch, địa hình, boss (damage profile & cơ chế đặc biệt), và độ dài màn.
- Giao diện web (`static/index.html`, `static/app.js`, `static/style.css`) tích hợp chọn/nhận diện nhiệm vụ liền mạch vào luồng tối ưu hiện tại, hiển thị Thẻ Phân tích Nhiệm vụ và lý do khắc chế trên từng build Top 5.

### Non-goals
- Không ghi, sửa, hay tạo file save `.sl2` (giữ nguyên nguyên tắc read-only 100%).
- Không tích hợp chế độ Arena, PvP Nest, hoặc hướng dẫn walkthrough từng bước di chuyển trong màn.
- Không tích hợp bảng giá COAM hay trạng thái mở khóa Shop của từng part.

### Anti-goals
- **Không đoán mù thành 1 đáp án duy nhất khi dữ liệu chưa chắc chắn:** Ở các đoạn Decision mở nhiều màn cùng lúc hoặc khi save dùng NG+/ID chưa map, không được khóa người dùng vào 1 màn sai mà phải hiện các lựa chọn khả dĩ để đổi trong 1 click.
- **Không làm hỏng workflow tối ưu tự do:** Người dùng vẫn có thể chọn chế độ không gắn Mission (dùng Preset + thanh trượt tự do như cũ) hoặc chỉnh tay thêm trọng số sau khi chọn Mission.
- **Không crash/trả về rỗng chỉ vì thiếu vũ khí khuyến nghị:** Với màn có vũ khí đặc thù (ví dụ `VE-60SNA` ở *Destroy the Ice Worm*), nếu kho chưa có hoặc bị exclude thì cảnh báo rõ trên UI và vẫn tối ưu build khả dĩ nhất trong kho (trừ khi part có sẵn trong kho và hợp lệ thì ưu tiên đưa vào).

---

## 3. Ràng buộc kỹ thuật (Constraints)

- **Định dạng `AC60000.sl2`:** Các section tiến trình (`MissionFlag`, `MissionAchieve`, `Unlock`, `ClearInfo`, `ForcedSortie`) tồn tại trong `USER_DATA000`, nhưng bảng ánh xạ ID số của toàn bộ 59 nhiệm vụ chưa có tài liệu công khai đầy đủ. Do đó bộ parser phải xử lý được trường hợp gặp ID lạ và fallback mượt sang suy đoán từ kho parts (`EquipData`).
- **Tính toàn vẹn & Bảo mật:** Giữ nguyên server local `127.0.0.1:8765`, whitelist đường dẫn save Steam, giới hạn upload 100 MB, và chế độ chỉ đọc.
- **Hiệu năng:** Thời gian chạy `/api/optimize` vẫn giữ mức nhanh (~100–300 ms); mọi tính toán mission modifier thực hiện trên metadata đã load sẵn trong RAM, không thêm vòng lặp tổ hợp nặng.
- **Ngôn ngữ:** Giao diện và giải thích chiến thuật viết bằng tiếng Việt, giữ nguyên tên parts và thuật ngữ Garage tiếng Anh (`AP`, `Direct Hit`, `PA Interference`, `Upward Speed`...).

---

## 4. Các phương án đã cân nhắc (Approaches)

1. **Hướng A — Tích hợp chọn/nhận diện Mission ngay ở Optimizer + Giải mã cờ tiến trình từ `.sl2` (Đã chọn):**
   - Đọc thêm `MissionFlag` / `MissionAchieve` / `Unlock` trong `save_parser.py` kết hợp suy đoán Chapter từ `EquipData` để gợi ý màn tiếp theo + các nhánh đang mở, kèm dropdown chọn tay theo Chapter.
   - Khi chọn Mission, `optimizer.py` tự áp dụng profile chiến thuật của màn vào việc chọn archetype, trọng số và chấm điểm Top 5 build ngay trên Tab 1.
   - *Đánh đổi:* Cần đối chiếu dần bảng ID màn trong `.sl2` (màn chưa có ID xác minh sẽ fallback về suy đoán kho đồ + chọn tay), nhưng trải nghiệm liền mạch nhất và tái sử dụng toàn bộ bảng so sánh chỉ số hiện có.
2. **Hướng B — Chỉ chọn tay Mission + Ước lượng Chapter từ kho parts (Không đọc cờ `.sl2`):**
   - Bỏ qua hoàn toàn `MissionFlag` / `MissionAchieve`, chỉ dựa vào `EquipData` để ước lượng Chapter.
   - *Đánh đổi:* Ít rủi ro sai ID ở NG+/NG++, triển khai nhanh hơn, nhưng không đáp ứng tốt yêu cầu "tự nhận biết nhiệm vụ tiếp theo" từ file save.
3. **Hướng C — Tách thành một Tab "Cố vấn theo Mission" riêng biệt:**
   - Giữ Tab 1 nguyên trạng, thêm Tab mới hiển thị riêng tư vấn và build theo màn.
   - *Đánh đổi:* Tách bạch nhưng lặp lại giao diện thẻ build, load bars và bảng so sánh chỉ số đã có sẵn ở Tab 1.

**Lý do chọn Hướng A:** Đáp ứng trọn vẹn cả hai vế "tự nhận biết nhiệm vụ tiếp theo" và "chọn tay phân tích build theo màn" trong cùng một luồng UX thống nhất, không trùng lặp UI.

---

## 5. Kiến trúc & Chi tiết thiết kế

### 5.1. Cơ sở dữ liệu nhiệm vụ (`data/missions.json`)

Mỗi entry đại diện cho 1 nhiệm vụ cốt truyện AC6 với schema chuẩn hóa:

```json
{
  "id": "ch1_11_attack_the_watchpoint",
  "order": 11,
  "chapter": 1,
  "code": "M11",
  "name": "Attack the Watchpoint",
  "name_vi": "Đột kích Trạm Canh Gác (Watchpoint)",
  "ng_cycle": "NG",
  "branch_group": null,
  "save_mission_ids": [],
  "clue_parts": ["SG-027 ZIMMERMAN", "VP-66LS"],
  "length": "medium",
  "terrain": {
    "tags": ["open_sky", "vertical"],
    "summary": "Khu vực công trình ngoài trời nhiều tầng cao, đấu boss cuối trên mặt sàn rộng thoáng."
  },
  "enemies": {
    "tags": ["mt_swarm", "ac_duel", "pulse_shield", "aerial_boss"],
    "summary": "Lính MT, pháo tự động, AC Sulla (cơ động) và Boss Balteus (Pulse Shield + mưa tên lửa)."
  },
  "boss": {
    "name": "AAP07: BALTEUS",
    "damage_profile": "explosive_energy",
    "notes": "Có Pulse Shield dày và xả tên lửa + đao lửa diện rộng; cần phá khiên nhanh và cơ động né đòn."
  },
  "required_weapons": [],
  "recommended_traits": ["pulse_shield_break", "stagger_punish", "aerial_mobility"],
  "preset_base": "pve_shield",
  "weights": {"ap": 55, "speed": 75, "stagger": 85, "damage": 90, "en": 75, "stability": 55},
  "preferred_archetypes": ["pulse_breaker", "melee_rush", "mid_kinetic", "energy_spec"],
  "score_profile": {
    "ammo_importance": "medium",
    "aoe_bonus": 0.02,
    "shield_break_bonus": 0.16,
    "vertical_bonus": 0.05,
    "tank_penalty": 0.04,
    "defense_bias": {"kinetic": 0.25, "energy": 0.35, "explosive": 0.40}
  },
  "tactical_summary": "Màn kết Chapter 1 chia 2 giai đoạn: vượt trạm qua Sulla rồi đánh Balteus. Ưu tiên vũ khí PA Interference cao (Pulse Gun / Pulse Blade) hoặc Stagger-Punish nhanh, tốc độ Boost/QB tốt để lướt qua loạt tên lửa."
}
```

Ghi chú dữ liệu:
- `ng_cycle`: `"NG"`, `"NG+"`, hoặc `"NG++"`.
- `branch_group`: gom các màn rẽ nhánh Decision mở cùng thời điểm (ví dụ *"Intercept the Redguns"* vs *"Ambush the Vespers"*), giúp UI hiển thị các lựa chọn song song khi save đang ở ngã rẽ.
- `save_mission_ids`: danh sách ID số (uint32 trong `MissionFlag` / `MissionAchieve`) nếu đã đối chiếu xác thực; để `[]` nếu chưa xác thực.
- `required_weapons`: mặc định `[]`; riêng màn đặc thù như *Destroy the Ice Worm* gắn `["VE-60SNA"]` (Stun Needle Launcher) với cơ chế ưu tiên nếu có trong kho.

### 5.2. Nhận diện tiến trình trong `backend/save_parser.py`

Mở rộng `_parse_save_bytes_inner` (chỉ đọc, không báo lỗi nếu section mới vắng mặt để tương thích ngược với unit test giả lập hiện có):
1. Tìm các section `MissionFlag`, `MissionAchieve`, `Unlock`, `ClearInfo` trực tiếp trong **`USER_DATA000` (`pt`, start=4)** (lưu ý: các section này nằm ở cấp `pt`, không nằm trong `GameDataMan`).
2. Giải mã phòng thủ (bounds-checked):
   - **`MissionFlag`**: Header 8 byte (`<II`), tiếp theo là mảng bản ghi 8 byte `(uint32 mission_id, uint32 state)` cho tới khi `mission_id == 0` hoặc hết buffer.
   - **`MissionAchieve`**: Chứa các danh sách nối tiếp dạng `<I count` theo sau bởi `count` bản ghi 5 byte `(uint32 mission_id, uint8 rank)` (trong đó `rank` từ `0..4` tương ứng rank S/A/B/C/D, còn `0xFF` là chưa có rank / mới mở hoặc đã thử).
3. Quy tắc phân loại bảo thủ (`infer_mission_progress(parsed_flags, owned)` — *quyết định kỹ thuật nhằm tránh đoán sai bitmask*):
   - **Tầng 1 — Save flags (`detection_mode = "save_flags"`):**
     - Chỉ đối chiếu với các mission đã có `save_mission_ids` xác thực trong `data/missions.json`.
     - Một màn đã map được coi là **đã qua (`cleared`)** nếu xuất hiện trong `MissionAchieve` với `rank != 0xFF`, **hoặc** xuất hiện trong `MissionFlag` với `state != 0` (như `0x03`, `0x13` ghi nhận trên save Chapter 1).
     - Một màn đã map xuất hiện trong `MissionFlag` với `state == 0` được coi là **đang mở / sắp tới (`open candidate`)**.
     - Chỉ trả `detection_mode = "save_flags"` và `confidence = "high"` khi có ít nhất 1 `save_mission_ids` khớp với save; chọn `recommended_mission_id` và `candidate_mission_ids` (tối đa 4 màn, gom đủ các màn cùng `branch_group` nếu ở ngã rẽ Decision).
     - Bảng `save_mission_ids` có thể bổ sung dần cho Chapter 2–5 trong `data/missions.json` mà không cần sửa code Python.
   - **Tầng 2 — Suy đoán theo kho đồ (`detection_mode = "inventory_inferred"`):** Khi chưa khớp được ID trong save (ví dụ các màn Chapter 2–5 chưa xác thực ID hoặc chế độ Demo/Sandbox), dựa vào số lượng part sở hữu và các part mốc (`clue_parts` trong `EquipData`) để ước lượng Chapter hiện tại và gợi ý `recommended_mission_id` + `candidate_mission_ids` ở Chapter đó với `confidence = "medium"` hoặc `"low"`.
4. Kết quả trả về trong payload của `/api/saves/load`, `/api/saves/upload`, và `/api/demo/{demo_id}` dưới khóa `mission_progress`:
   ```json
   {
     "detection_mode": "save_flags | inventory_inferred",
     "confidence": "high | medium | low",
     "recommended_mission_id": "...",
     "candidate_mission_ids": ["...", "..."],
     "cleared_mission_ids": ["..."],
     "inferred_chapter": 1,
     "note": "Giải thích ngắn cách app nhận diện..."
   }
   ```

### 5.3. Tối ưu & Phân tích theo Nhiệm vụ (`backend/optimizer.py` & `backend/stats.py`)

1. **Module dữ liệu & helper:** Load `data/missions.json` một lần (như `parts_data.json` trong `stats.py`), cung cấp `MISSION_CATALOG` tra cứu theo `id`.
2. **Tham số mới & Quy tắc ưu tiên (`mission_id`, `preset`, `weights`):**
   - `OptimizeRequest` & `UpgradesRequest` thêm `mission_id: str | None = None` và `use_mission_preset: bool = True` (mặc định khi mới chọn màn, dùng `preset_base` + `weights` của màn; khi người dùng chủ động bấm Preset khác trong lúc vẫn giữ màn, `use_mission_preset = False` để `preset` và `weights` của người dùng quyết định lối chơi/archetype).
   - Khi `mission_id` hợp lệ:
     - **Chọn Archetype (`_select_active_archetypes`):** Nếu `use_mission_preset` là `True`, ưu tiên thứ tự `mission["preferred_archetypes"]`. Nếu người dùng đã bấm sang Preset khác (ví dụ chọn `pve_tank` trên màn Balteus), ưu tiên danh sách archetype của Preset đó (`pve_tank`), nhưng vẫn giữ nguyên toàn bộ phân tích chiến thuật và `score_profile` của Mission.
     - **Chấm điểm không cộng dồn trùng (`score_build` — *quyết định kỹ thuật*):** Khi `mission` đang bật, toàn bộ khối điều chỉnh `mission["score_profile"]` **thay thế** khối điều chỉnh cứng `if preset_id == "pve_shield" / "pve_mission" / "pve_boss" / "pve_tank"` (tránh cộng dồn hai lần như `+0.24` của `pve_shield` với `+0.16` của `shield_break_bonus`). Các modifier áp dụng theo đặc điểm màn:
       - **Độ dài & đám đông (`length == "long"`, `mt_swarm`):** Tăng phạt `lowAmmoCount` (tránh súng hết đạn giữa màn dài như *Intercept the Redguns* / *Eliminate the Enforcement Squads*), thưởng vũ khí `aoeWeaponCount` và hiệu quả EN duy trì.
       - **Khiên (`pulse_shield`):** Thưởng `maxPAInterference` theo hệ số `shield_break_bonus`.
       - **Địa hình & độ cao (`open_sky`, `vertical`, `aerial_boss`):** Thưởng `upwardSpeed`, `abSpeed`, `hoverSpeed` (Tetrapod), `enCapacity`; phạt nhẹ build Tank chậm chạp nếu màn đòi hỏi leo tầng/bay đuổi boss (`tank_penalty`).
       - **Hành lang hẹp (`tight_corridor`):** Giảm nhẹ điểm cho loadout phụ thuộc nhiều tên lửa dọc/bay cao, ưu tiên cận chiến, shotgun/rifle/bazooka phản ứng nhanh.
       - **Boss Damage Profile (`defense_bias`):** Tính thêm thành phần `missionEffectiveAP` theo tỷ lệ `kinetic / energy / explosive` của boss trong màn đó để đánh giá giáp chính xác hơn mức trung bình đều 1/3.
       - **Vũ khí bắt buộc/đặc thù (`required_weapons`, vd `VE-60SNA` ở Ice Worm):** Trong `_generate_weapon_loadouts`, nếu vũ khí đó có trong kho (và không bị `excluded` hoặc bị khóa slot khác chặn), đảm bảo các loadout ứng viên có chứa vũ khí đó và cộng điểm ưu tiên khi chấm; nếu không có trong kho thì gắn cảnh báo vào response `mission_warnings`.
     - **Giải thích build (`_explain_build`):** Thêm 1–2 gạch đầu dòng gắn trực tiếp với màn đang chọn (ví dụ: hợp địa hình bay cao, đủ đạn đánh màn dài, có vũ khí phá Pulse Shield của boss, giáp kháng đúng hệ sát thương của boss).
3. **API (`backend/main.py`):**
   - `GET /api/meta`: thêm `"missions"` (danh sách mission với đầy đủ thông tin hiển thị + trọng số/preset nền) và `"chapters"` (1–5).
   - `POST /api/optimize` & `POST /api/upgrades`: thêm `mission_id: str | None = None` và `use_mission_preset: bool = True`, trả về thêm `mission` (metadata tóm tắt của màn đã áp dụng) và `mission_warnings: list[str]`.

### 5.4. Giao diện người dùng (`static/index.html`, `static/style.css`, `static/app.js`)

1. **Sidebar — Khối "Nhiệm vụ (Mission)":** Đặt đầu sidebar (trước Preset):
   - Dòng trạng thái nhận diện (pill màu hiển thị: `Từ Save`, `Ước lượng (Tự chọn)`, hoặc `Chọn tay`) kèm giải thích ngắn `mission_progress.note`.
   - Nếu `candidate_mission_ids` có từ 2 màn trở lên (ví dụ đoạn rẽ nhánh Decision hoặc khi ước lượng nhiều màn cùng Chapter), hiển thị các nút pill chọn nhanh ngay bên dưới để đổi chỉ với 1 click.
   - `<select id="missionSelect">` phân nhóm `<optgroup>` theo `Chapter 1` → `Chapter 5` (có ký hiệu `[NG+]` / `[NG++]` cho màn đặc biệt) và lựa chọn đầu tiên `"— Tự do (Không theo Mission) —"`.
   - **Hành vi tự chọn & reload save (theo yêu cầu người dùng + giữ trạng thái tay):**
     - Khi nạp Save mới hoặc Demo lần đầu (`missionSelectionMode === "auto"`): **luôn tự động chọn sẵn `recommended_mission_id`** (kể cả khi `confidence` ở mức `medium`/`low`), điền `state.preset` + `state.weights` từ màn đó, và chạy tối ưu ngay.
     - Khi `auto-watch` (6 giây) phát hiện save thay đổi và nạp lại: nếu người dùng đã tự chọn màn hoặc chọn `"— Tự do —"` (`missionSelectionMode === "manual"`), **giữ nguyên lựa chọn của người dùng** (chỉ cập nhật gợi ý mới ở badge/pill kèm nút `"Dùng gợi ý từ Save"` nếu khác nhau).
     - **Khi đang chọn Mission mà bấm sang Preset khác:** **Giữ nguyên Mission đang chọn** (giữ Thẻ Phân tích Nhiệm vụ và các điều kiện boss/địa hình/độ dài của màn), cập nhật `use_mission_preset = false`, đổi `state.preset` và `state.weights` theo Preset mới bấm rồi chạy lại tối ưu (ví dụ: vẫn phân tích cho màn Balteus nhưng theo lối `Tank / Brute-Force`). Muốn thoát hẳn chế độ Mission thì chọn `"— Tự do (Không theo Mission) —"` trong dropdown.
2. **Tab 1 — Thẻ Phân tích Nhiệm vụ (`#missionBriefCard`):** Hiển thị ngay phía trên `#baselineAnalysis` / `#topBuildsList` khi đang chọn 1 màn:
   - Tiêu đề màn, Chapter, huy hiệu độ dài (`Ngắn` / `Trung bình` / `Dài`), boss chính (nếu có).
   - 3 mục gọn gàng: **Kẻ địch**, **Địa hình**, **Gợi ý chiến thuật** + khung cảnh báo vàng nếu thiếu `required_weapons` (như `VE-60SNA`).
   - Liệt kê ngắn các **Lối build phù hợp** (`preferred_archetypes`) cho màn này để người chơi nắm ngay bức tranh trước khi đọc từng build Top 5.
3. **Tab 2 (`Nâng cấp đáng mua`):** Khi đang chọn 1 Mission, gửi kèm `mission_id` tới `/api/upgrades` và hiển thị chú thích rõ nâng cấp đang tính riêng cho màn đó (hữu ích khi thiếu part khắc chế như `VE-60SNA` hoặc `Pulse Gun`).

---

## 6. Phần để lại cho bước lập kế hoạch & cài đặt (Left to the Builder)

- Biên soạn đầy đủ dữ liệu ~59 nhiệm vụ vào `data/missions.json` dựa trên thông tin chiến dịch chuẩn của AC6 (Chapter 1–5, Decision, NG+/NG++), kèm xác thực dần các `save_mission_ids` có thể kiểm chứng được từ save mẫu.
- Tinh chỉnh các hằng số trọng số/modifier trong `score_build` để đảm bảo mỗi màn cho ra ít nhất 3–5 build đa dạng nhưng thực sự khớp đặc thù màn (không bị 1 archetype chiếm toàn bộ Top 5 trừ khi ràng buộc bắt buộc).
- Viết bộ unit & integration tests trong `tests/test_core.py`: schema `missions.json`, parser đọc `MissionFlag`/`MissionAchieve` + fallback inventory, mission scoring cho màn dài/có khiên/kháng boss/Ice Worm, và API `/api/meta`, `/api/optimize`, `/api/upgrades` với `mission_id`.
