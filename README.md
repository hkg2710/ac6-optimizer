# AC6 Build Optimizer

Ứng dụng web chạy cục bộ (local) cho **Armored Core VI: Fires of Rubicon** (PC Steam). Tool tự động đọc file save `AC60000.sl2` theo chế độ **chỉ đọc (read-only)**, nhận diện chính xác toàn bộ parts bạn đang sở hữu, tính lại chỉ số AC theo công thức **patch 1.09**, rồi tối ưu ra **Top 5 build thuần PvE khác biệt** kèm bảng so sánh trực tiếp với build hiện tại.

> **An toàn với EAC / Online:** Ứng dụng chỉ giải mã `USER_DATA000` trong bộ nhớ để đọc danh sách parts và build đang trang bị. **Không bao giờ ghi hay chỉnh sửa file save.**

---

## Tính năng chính

- **Tự động đọc save `AC60000.sl2`**:
  - Quét thư mục Steam mặc định `%APPDATA%\ArmoredCore6\<SteamID>\AC60000.sl2`.
  - Hỗ trợ chọn tay file `.sl2` (upload qua trình duyệt) và tự phát hiện khi game vừa lưu để tối ưu lại.
  - Giải mã `BND4` / AES-128-CBC và xác minh checksum MD5; tách riêng quyền sở hữu tay Phải / Trái (`R-Arm`, `L-Arm`, `R-Back`, `L-Back`).
  - Khóa bảo mật local: server chạy ở `127.0.0.1:8765`, không bật CORS mở rộng, và chỉ cho phép đọc đường dẫn nằm trong thư mục Steam AC6 mặc định.
- **Chế độ Demo / Sandbox**: Thử ngay mà không cần file save với 3 preset kho đồ: `Chapter 1`, `Giữa game (Chapter 3-4)`, và `Full 231 parts`.
- **Tự phân tích build hiện tại**: Chẩn đoán lối chơi đang dùng, điểm mạnh synergy và các lỗi lắp ghép (vùng trọng lượng chết 75k–80k, vũ khí gây khựng Firing Stance trên Biped/RJ, `BASHO` Firearm Spec thấp cho súng tầm xa, Coral Gen thiếu `Supply Adj`, Tank mang Melee, v.v.).
- **5 Preset thuần PvE** (xây dựng theo logic archetype & synergy):
  - **Tự phân tích PvE** (`pve_auto`, mặc định): tự phân tích kho đồ & part đang khóa để đề xuất các archetype mạnh nhất (`melee_rush`, `mid_kinetic`, `energy_spec`, `tetra_artillery`, `missile_kite`, `tank_juggernaut`, `pulse_breaker`).
  - **Boss / S-Rank** (`pve_boss`): ưu tiên phá Stagger nhanh + Direct Hit punish + melee (kiểu `ZIMMERMAN` / `HALDEMAN` / `Pulse Blade` / `ASHMEAD`), `ASSAULT ARMOR`.
  - **Cày Mission / Đa năng** (`pve_mission`): cân bằng AP, sustained DPS, đạn AoE/lượng đạn dồi dào, hồi EN mượt, `PULSE ARMOR`.
  - **Tank / Brute-Force** (`pve_tank`): tối đa AP, Stability và tải trọng chân `Tank` (`BORNEMISSZA` / `VE-42B`), `TERMINAL ARMOR`.
  - **Phá Shield (Pulse)** (`pve_shield`): ưu tiên vũ khí `PA Interference` cao (`Pulse Gun` / `KRANICH`) kết hợp Direct Hit punish cho Balteus và boss có khiên, `ASSAULT ARMOR`.
- **Tùy chỉnh trọng số & ràng buộc cứng**:
  - Thanh trượt trọng số: `AP`, `Speed`, `Stagger`, `Damage`, `EN`, `Stability`.
  - **Khóa (Lock)** bất kỳ slot nào trong 12 slot (4 Weapons, 4 Frame, Booster, FCS, Generator, Expansion).
  - **Lọc loại chân** (`Bipedal`, `Reverse-Joint`, `Tetrapod`, `Tank`) và **loại trừ (Exclude)** part không muốn dùng.
  - Luôn đảm bảo build hợp lệ: không `Overburdened`, không `Arms Overburdened`, không `EN Shortfall`.
  - Tương thích đúng luật `Tank` legs (không dùng booster) và **Weapon Bay** (chặn gắn trùng cùng 1 vũ khí trên tay và vai cùng bên).
- **OS Tuning**: Chỉnh tay bonus sát thương (`Kinetic`, `Explosive`, `Energy`, `Melee`, `Direct Hit`), giảm sát thương (`ACS Mitigation`), và bật/tắt `Weapon Bay` (lưu cục bộ trong `localStorage`).
- **Tab Nâng cấp đáng mua**: Thử thay từng slot bằng các part chưa sở hữu để tìm món nâng điểm mạnh nhất, kèm **Dream Build (Full 231 parts)** và danh sách các part còn thiếu.
- **Giao diện tiếng Việt**: Giữ nguyên tên parts và thuật ngữ chỉ số tiếng Anh chuẩn trong Garage (`AP`, `EN Load`, `Attitude Stability`, `Direct Hit`...) để dễ tìm trong game.

---

## Cài đặt & chạy

### Yêu cầu
- Windows (để tự tìm save Steam; upload `.sl2` thủ công vẫn chạy được trên môi trường khác).
- Python **3.10+** (đã test trên Python 3.14).

### Cài dependencies
```powershell
git clone https://github.com/hkg2710/ac6-optimizer.git
cd ac6-optimizer
python -m pip install -r requirements.txt
```

### Khởi chạy
- **Cách nhanh (Windows):** chạy double-click [`start.bat`](start.bat).
- **Cách thủ công:**
  ```powershell
  python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
  ```
  Sau đó mở trình duyệt tại `http://127.0.0.1:8765`.

---

## Cấu trúc dự án

```text
ac6-optimizer/
├── backend/
│   ├── main.py          # FastAPI server, API routes, Demo/Sandbox presets
│   ├── save_parser.py   # Read-only parser cho AC60000.sl2 (BND4 + AES-128-CBC + MD5)
│   ├── stats.py         # Catalog 231 parts & công thức tính chỉ số AC (patch 1.09)
│   └── optimizer.py     # Beam search (vũ khí) + coordinate ascent (frame/inner) & upgrade analysis
├── data/
│   ├── parts_data.json  # Dữ liệu chỉ số 231 parts (patch 1.09)
│   └── id_map.json      # Mapping internal part ID -> tên part (227/227 non-expansion parts)
├── static/
│   ├── index.html       # Giao diện web
│   ├── style.css        # Theme dark-slate
│   └── app.js           # State, gọi API, auto-watch save, so sánh chỉ số
├── tests/
│   └── test_core.py     # Bộ unit & integration tests (công thức 1.09, archetype PvE, parser SL2, API)
├── requirements.txt
└── start.bat
```

## API chính

| Endpoint | Method | Mô tả |
|---|---|---|
| `/api/meta` | `GET` | Trả về 5 preset PvE, loại chân, danh mục tối giản (`name`, `legType`), và demo presets. |
| `/api/saves/load` | `GET` | Đọc `AC60000.sl2` trong thư mục Steam AC6 mặc định (từ chối path ngoài whitelist với `403`). |
| `/api/saves/check` | `GET` | Kiểm tra `mtime`/`size` của save đã phát hiện để UI tự làm mới. |
| `/api/saves/upload` | `POST` | Upload và phân tích file `.sl2` thủ công (chỉ đọc trong bộ nhớ, giới hạn 100 MB). |
| `/api/demo/{demo_id}` | `GET` | Nạp kho đồ Demo/Sandbox (`chapter1`, `midgame`, `full`). |
| `/api/optimize` | `POST` | Trả về Top `k` (1–10) build hợp lệ khác biệt kèm lý do chọn và baseline so sánh. |
| `/api/upgrades` | `POST` | Gợi ý nâng cấp từng part chưa sở hữu + Dream Build toàn game. |

## Chạy kiểm thử

```powershell
python -m unittest tests/test_core.py -v
```

Bộ test kiểm tra: số lượng catalog, quy tắc Tank/booster, `EN Shortfall`/`Overburdened`, `EnergyFirearmSpec` (loại trừ missile/orbit/drone/turret), `OS Tuning` (gồm cả `Infinity`/`NaN`), parse file `BND4` cắt cụt và `.sl2` mã hóa giả lập, luật `Weapon Bay`, lock/exclude, upgrade analysis, và chặn path tùy ý.

---

## Giới hạn hiện tại

- **OS Tuning & Core Expansion**: Thứ tự byte chi tiết bên trong section `OsReinforce` (80 byte) chưa có tài liệu công khai đầy đủ. Do đó `Core Expansion` (`Assault/Pulse/Terminal Armor`, `Pulse Protection`) chưa tự đọc từ `.sl2`; nếu save đã nâng cấp OS Tuning, app sẽ nhắc bạn tự chỉnh lại slider trong giao diện.
- **Giá COAM & điều kiện mở khóa Shop**: Tab `Nâng cấp đáng mua` so sánh trên toàn bộ database patch 1.09, chưa tích hợp bảng giá COAM hay trạng thái mở khóa theo chapter.
- **Tối ưu theo heuristic**: Optimizer dùng beam search + coordinate ascent để chạy nhanh trong ~100–300 ms nên rất sát tối ưu thực tế nhưng không vét cạn toàn bộ không gian tổ hợp.

---

## Nguồn dữ liệu & Ghi công

- Dữ liệu chỉ số **patch 1.09** (231 parts) và công thức tính toán tham khảo từ **[matteosal/ac6-advanced-garage](https://github.com/matteosal/ac6-advanced-garage)** *(lưu ý: repo gốc hiện không kèm file LICENSE; dữ liệu chỉ được giữ lại cho mục đích tham khảo/cá nhân hóa công cụ cộng đồng)*.
- Mapping internal part IDs tham khảo từ **[vawser/ACVI-Documentation](https://github.com/vawser/ACVI-Documentation)** (Paramdex) và **[DeltaSilver/Armored-Core-6-Archipelago](https://github.com/DeltaSilver/Armored-Core-6-Archipelago)**.
- Định dạng container `BND4` / khóa AES-128-CBC tham khảo từ **[Nordgaren/ArmoredCore6SaveTransferTool](https://github.com/Nordgaren/ArmoredCore6SaveTransferTool)**.
