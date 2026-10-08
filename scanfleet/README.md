# scanfleet — quét định kỳ danh sách domain bằng ARTEX

Nhập danh sách domain/subdomain từ Excel, tạo task ARTEX cho **từng domain**, và
chạy **lần lượt** theo chu kỳ lặp lại.

Công cụ này không sửa gì trong ARTEX — chỉ gọi HTTP API có sẵn.

---

## 1. Mô hình hoạt động

**Một task = một domain + toàn bộ subdomain của nó.**

```
assets.xlsx                    ARTEX
──────────────────────         ────────────────────────────────────
tutus.security  + 3 sub   →    task "tutus.security"   (scope: 4 host)
vinsoc.vn       + 2 sub   →    task "vinsoc.vn"        (scope: 3 host)
vinhomes.vn     + 0 sub   →    task "vinhomes.vn"      (scope: 1 host)
```

Subdomain được nạp làm asset **gắn với task đó**. Vì `POST /api/assets` tự suy
ra scope từ asset nhận được, chính thao tác nạp này định nghĩa phạm vi được phép
kiểm thử của task — không cần khai báo scope riêng.

**Thứ tự chạy do ARTEX lo, không phải vòng lặp trong script.** `cycle` tạo hết
task một lượt; nhờ cap đồng thời, chỉ N task chạy cùng lúc, phần còn lại nằm
`queued` và engine tự kéo task kế tiếp vào khi có slot trống. Bạn không phải chờ
hay bấm gì giữa chừng.

Không tách mỗi subdomain thành một task: 8000 subdomain sẽ thành 8000 agent LLM
riêng — vừa rất đắt vừa mất ngữ cảnh chung của cả hệ thống.

---

## 2. Yêu cầu

- ARTEX đang chạy và truy cập được (mặc định `http://127.0.0.1:8787`)
- Đã cấu hình một LLM profile và **đặt làm active**
- Python 3 với `requests` (đã có sẵn trên máy)

Không cần cài thêm gói nào. File `.xlsx` được đọc bằng thư viện chuẩn, vì Python
trên máy này bị PEP 668 chặn `pip install`.

---

## 3. Cấu hình

### 3.1. Mật khẩu

```bash
cd scanfleet
printf '%s' 'MẬT-KHẨU-ARTEX' > .secret
chmod 600 .secret
```

Mật khẩu **không bao giờ** nằm trong `config.json`, để file config vẫn an toàn
khi sao chép hay chia sẻ. Có thể dùng biến môi trường `ARTEX_PASSWORD` thay thế.

### 3.2. `config.json`

```bash
cp config.example.json config.json
```

| Trường | Ý nghĩa | Gợi ý |
| --- | --- | --- |
| `base_url` | Địa chỉ ARTEX | `http://127.0.0.1:8787` |
| `username` | Tài khoản đăng nhập | `ARTEX` |
| `concurrency_limit` | Số task chạy đồng thời | `2` — xem mục 7 |
| `timeout_seconds` | Giới hạn thời gian mỗi task | `10800` (3 giờ) |
| `create_delay_ms` | Giãn cách giữa mỗi lần tạo task | `200` |
| `settle_timeout_sec` | Chờ tối đa để task đầu "ổn định" | `90` |
| `plan_heartbeat_seconds` | Nhịp đánh thức planner | `600` (tối thiểu, dưới mức này tự nâng lên) |
| `company_name` | Tên công ty khi dùng `--with-companies` | Tên tập đoàn |
| `round_prefix` | Tiền tố tên vòng quét | `round` → `round-2026-10-08` |
| `excel.path` | Đường dẫn file Excel | `assets.xlsx` |
| `excel.sheet` | Tên sheet, `null` = sheet đầu tiên | `null` |
| `excel.domain_col` | Tên cột domain | `domain` |
| `excel.subdomain_col` | Tên cột subdomain | `subdomain` |
| `description_template` | Mô tả task, có `{domain}` `{count}` | |
| `goal_template` | **Mục tiêu giao cho agent**, có `{domain}` `{count}` | |

`goal_template` là thứ đáng chỉnh nhất: nó là chỉ thị agent nhận được. Mặc định
yêu cầu chỉ báo lỗ hổng khai thác được, kèm bằng chứng tái hiện, và bám chặt
phạm vi đã khai báo.

---

## 4. Định dạng file Excel

Dòng đầu là **header bắt buộc**, mỗi dòng sau là **một subdomain**:

| domain | subdomain |
| --- | --- |
| tutus.security | dev-app.tutus.security |
| tutus.security | api.tutus.security |
| vinsoc.vn | portal.vinsoc.vn |
| vinhomes.vn | *(để trống)* |

Mở `template.xlsx` kèm theo, xoá dữ liệu mẫu rồi điền của bạn.

Domain lặp lại ở mỗi dòng — đúng như vậy, đó là dạng xuất chuẩn của công cụ
recon. File `assets.xlsx` hiện tại có 7.358 dòng → 107 domain, 7.328 subdomain.

Dòng có subdomain trùng chính domain (ví dụ `8wonder.vn | 8wonder.vn`) là hợp lệ:
importer hiểu đó là domain gốc và không nạp trùng.

Importer tự xử lý:

- **Chuẩn hoá**: viết thường, bỏ `https://`, bỏ `:port`, bỏ đường dẫn, bỏ dấu `.`
  cuối → dán thẳng từ công cụ recon được.
- **Khử trùng lặp** tự động.
- **Cột subdomain để trống** = chỉ quét domain gốc, vẫn tạo task.
- **Loại bỏ subdomain không thuộc domain cùng dòng**, và báo số lượng bị loại.
  Đây là chặn an toàn: nếu nhận, nó sẽ âm thầm mở rộng phạm vi kiểm thử sang tài
  sản của bên thứ ba không được ủy quyền.

---

## 5. Chạy lần đầu

```bash
cd /home/namhv8/tools/ARTEX/scanfleet

python3 fleet.py status                      # 1. kiểm tra đăng nhập + kết nối
python3 fleet.py setup                       # 2. BẮT BUỘC: bật cap đồng thời
python3 fleet.py import --xlsx assets.xlsx   # 3. Excel -> inventory.json
python3 fleet.py cycle --dry-run             # 4. xem sẽ tạo gì, chưa đụng gì
python3 fleet.py cycle --limit 5             # 5. chạy thử 5 domain
python3 fleet.py status                      # 6. theo dõi
```

**Bước 2 là quan trọng nhất.** Mặc định ARTEX **tắt** giới hạn đồng thời; bỏ qua
bước này rồi chạy `cycle` đầy đủ sẽ khởi động hàng trăm task cùng lúc và làm
nghẽn endpoint LLM.

Sau khi 5 task pilot xong, đo thời gian và lượng token thực tế rồi mới chạy toàn
bộ:

```bash
python3 fleet.py cycle                       # toàn bộ danh sách
```

### Đăng ký công ty (tuỳ chọn)

```bash
python3 fleet.py import --xlsx assets.xlsx --with-companies
```

Tạo một company trong ARTEX và thêm mọi domain vào scope của nó. Hữu ích khi
muốn gom tài sản theo tập đoàn trên trang Assets; không bắt buộc để quét.

---

## 6. Chạy định kỳ

```bash
./install-timer.sh
```

Cài systemd **user timer**, chạy `fleet.py cycle` vào 02:00 mỗi thứ Hai. Không
cần quyền root.

```bash
sudo loginctl enable-linger $USER    # để timer chạy cả khi đã đăng xuất
systemctl --user list-timers artex-scanfleet.timer
systemctl --user status artex-scanfleet.service
journalctl --user -u artex-scanfleet.service -n 50
```

Đổi lịch: sửa `OnCalendar` trong `~/.config/systemd/user/artex-scanfleet.timer`
rồi `systemctl --user daemon-reload`.

Gỡ: `systemctl --user disable --now artex-scanfleet.timer`

### Cơ chế vòng quét

Mỗi vòng là một **task category** tên `round-YYYY-MM-DD`. `cycle` bỏ qua domain
đã có task trong vòng hiện tại, nên:

- Chạy lại sau khi gián đoạn thì **tiếp tục**, không tạo trùng.
- Task của các vòng cũ và task tạo tay (không có category) **không bị ảnh hưởng**.

Muốn quét lại sớm hơn lịch: `python3 fleet.py cycle --round <tên-mới>`

---

## 7. Tinh chỉnh thông lượng

Mỗi task là **một agent LLM tự hành đầy đủ**, không phải scanner. Hai tham số
quyết định mọi thứ:

**`concurrency_limit`** — mỗi task chạy `workers` agent con (mặc định 3 trong
ARTEX), nên endpoint LLM nhận `limit × workers` luồng song song. Một endpoint
self-hosted nghẽn rất nhanh:

Với danh sách hiện tại (**107 domain**, 7.328 subdomain):

Thời gian một vòng, **trường hợp xấu nhất** (mọi task chạy hết ngân sách):

| limit | Luồng LLM | timeout 30 phút | **timeout 3 giờ (hiện tại)** |
| --- | --- | --- | --- |
| **2 (hiện tại)** | 6 | ~27 giờ | **~160 giờ (6,7 ngày)** |
| 3 | 9 | ~18 giờ | ~107 giờ (4,5 ngày) |
| 5 | 15 | ~11 giờ | ~64 giờ (2,7 ngày) |
| 10 | 30 | ~5 giờ — hầu như chắc chắn nghẽn LLM |

Thực tế ngắn hơn nhiều vì khoảng một nửa số task kết luận sớm (quan sát: 214s,
499s, 804s) thay vì chạy hết ngân sách. Ước tính thực tế ở cap 2 / 3 giờ là
**3,5–5 ngày** một vòng.

⚠️ Ở cap 2 với timeout 3 giờ, trường hợp xấu nhất (6,7 ngày) **gần chạm chu kỳ
tuần**. Nếu thấy vòng thường xuyên kéo quá 5 ngày, nâng `concurrency_limit` lên
3 — nhưng chỉ khi vLLM chịu được 9 luồng song song.

**`timeout_seconds`** — chặn trên cho một domain. Thiếu nó, một domain có thể
chạy vô hạn và **chặn cả hàng đợi**.

Sửa `config.json` rồi chạy lại `python3 fleet.py setup` để áp giá trị mới.

### Vì sao `cycle` tạo task chậm lúc đầu

ARTEX chỉ tính một task vào cap đồng thời khi nó đã **`ready`** — mà task mới tạo
phải qua bước seed và goal decomposition (**có gọi LLM**) mới ready. Trong khoảng
đó nó chưa chiếm slot, nên nếu tạo task kế tiếp ngay thì cap chưa có hiệu lực và
nhiều task cùng được admit vượt giới hạn. Hậu quả quan sát được: 4 task được cấp
slot trong khi cap là 2, và **một task kẹt ở trạng thái lửng** — không nằm trong
hàng đợi nhưng cũng không bao giờ chạy, chiếm slot vô thời hạn.

Nên `cycle` **chờ từng task đầu ổn định** rồi mới tạo tiếp. Ngay khi ARTEX bắt
đầu trả về `queued=true` (cap đã chạm), phần còn lại được tạo ở tốc độ đầy đủ —
vì từ lúc đó quy tắc backlog tự xếp hàng mọi task. Thực tế chỉ 2–3 task đầu phải
chờ.

Nếu vẫn thấy task kẹt, dùng `fleet.py doctor` (mục 9).

### Chốt chặn chồng vòng

Vì một vòng có thể kéo dài nhiều ngày, `cycle` **từ chối** tạo vòng mới khi vòng
trước còn task chưa xong:

```
REFUSING: 99 tasks from an earlier round are still pending:
  round-2026-10-08: 99 unfinished
Let it drain, or re-run with --force to queue this round anyway.
```

Nhờ vậy timer hàng tuần không chồng vòng mới lên vòng đang chạy (sẽ nhân đôi
hàng đợi và làm cả hai cùng chậm). Dùng `--force` nếu thực sự muốn ép.

---

## 8. Tham chiếu lệnh

| Lệnh | Tác dụng |
| --- | --- |
| `fleet.py status` | Tiến độ vòng hiện tại, số task theo trạng thái |
| `fleet.py status --round <tên>` | Tiến độ một vòng cụ thể |
| `fleet.py setup` | Áp `concurrency_limit` từ config |
| `fleet.py import --xlsx F` | Excel → `inventory.json` |
| `fleet.py import --xlsx F --with-companies` | Nạp thêm company + scope |
| `fleet.py cycle --dry-run` | Liệt kê sẽ tạo gì, không thay đổi gì |
| `fleet.py cycle --limit N` | Chỉ tạo N domain đầu (chạy thử) |
| `fleet.py cycle` | Tạo task cho toàn bộ domain còn thiếu |
| `fleet.py cycle --round <tên>` | Tạo vòng với tên tự đặt |
| `fleet.py cycle --force` | Tạo vòng mới dù vòng cũ chưa xong |
| `fleet.py doctor` | Tìm task chiếm slot mà không chạy |
| `fleet.py doctor --kick` | Đánh thức các task đó (pause + resume) |

---

## 9. Xử lý sự cố

**`fleet.py status` báo lỗi đăng nhập**
Kiểm tra `.secret` đúng mật khẩu và `base_url` đúng. Thử `curl http://127.0.0.1:8787/api/auth/status`.

**Task tạo xong nhưng mãi ở trạng thái `created`**
Chưa có LLM profile nào được **active**, hoặc profile sai định dạng. Xem log:
`docker compose logs artex | grep -i "planning failed"`. Lỗi `status 422` thường
là sai `format` của profile — endpoint litellm/vLLM cần `openai` (Chat
Completions), không phải `openai-responses`.

**Hàng trăm task cùng chạy một lúc**
Chưa chạy `fleet.py setup`. Chạy ngay, cap sẽ áp cho các task khởi động sau.

**Số task đang chạy ít hơn cap**
Có task kẹt ở trạng thái lửng: giữ slot nhưng không chạy (`status=created`,
`queued=false`). Chạy `fleet.py doctor` để tìm, `--kick` để gỡ:

```
running: 1   holding a slot but not running: 1
  #22 fgf.vn
```

Nên kiểm tra định kỳ: một slot kẹt âm thầm sẽ kéo dài cả vòng mà không có dấu
hiệu rõ ràng.

**Báo `N/M assets rejected — scope is short`**
Một số host bị ARTEX từ chối nên **không nằm trong scope** của task đó. Thường do
định dạng sai trong Excel. Kiểm tra lại các dòng của domain được nêu.

**Import báo loại nhiều dòng**
`subdomain not under its domain` nghĩa là cột subdomain không khớp cột domain
cùng dòng. Sửa file Excel — đừng bỏ qua, vì đó là ranh giới ủy quyền.

**Không mở được `http://127.0.0.1:8787` khi bật Cloudflare ZTNA**
WARP chiếm route và chặn firewall dải bridge Docker. Đã xử lý bằng
`docker-compose.override.yml` (host networking, chỉ bind loopback). Fix triệt để:
nhờ admin Zero Trust thêm `172.16.0.0/12` vào Split Tunnels (Exclude).

---

## 10. Danh sách file

| File | Vai trò |
| --- | --- |
| `fleet.py` | CLI: `import` / `setup` / `cycle` / `status` |
| `artex.py` | Client gọi API ARTEX |
| `xlsx.py` | Bộ đọc `.xlsx` không phụ thuộc gói ngoài |
| `config.json` | Cấu hình của bạn (không chứa mật khẩu) |
| `config.example.json` | Mẫu để sao chép |
| `.secret` | Mật khẩu ARTEX, `chmod 600`, không commit |
| `template.xlsx` | File Excel mẫu để điền |
| `inventory.json` | Sinh ra: `{domain: [subdomain...]}` |
| `install-timer.sh` | Cài systemd timer hàng tuần |

Thư mục `scanfleet/` nằm trong `.git/info/exclude` nên không hiện trong
`git status` và sống sót qua mọi lần `git pull` của ARTEX.
