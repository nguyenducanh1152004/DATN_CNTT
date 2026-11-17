# 🏥 Hệ Thống Y Tế Thông Minh (Medical Smart Care Platform)

> Đồ án tốt nghiệp ngành Công nghệ Thông tin: nền tảng web hỗ trợ **chẩn đoán bệnh bằng AI** từ triệu chứng tiếng Việt, **phát hiện viêm phổi qua ảnh X-quang**, **theo dõi chỉ số sức khỏe** cá nhân và **trợ lý AI chat** tư vấn sức khỏe.

⚠️ **Lưu ý:** Kết quả từ AI chỉ mang tính tham khảo, **không thay thế** chẩn đoán của bác sĩ.

---

## 📑 Mục lục

1. [Tính năng chính](#-tính-năng-chính)
2. [Công nghệ sử dụng](#-công-nghệ-sử-dụng)
3. [Kiến trúc hệ thống](#-kiến-trúc-hệ-thống)
4. [Cấu trúc thư mục](#-cấu-trúc-thư-mục)
5. [Yêu cầu hệ thống](#-yêu-cầu-hệ-thống)
6. [Cài đặt và chạy](#-cài-đặt-và-chạy)
7. [Cấu hình biến môi trường](#-cấu-hình-biến-môi-trường-env)
8. [Tài khoản mặc định](#-tài-khoản-mặc-định)
9. [Các mô hình AI](#-các-mô-hình-ai)
10. [Cơ sở dữ liệu](#-cơ-sở-dữ-liệu)
11. [Danh sách Routes & API](#-danh-sách-routes--api)
12. [Xử lý sự cố](#-xử-lý-sự-cố)
13. [Bảo mật](#-bảo-mật)

---

## ✨ Tính năng chính

### 👤 Người dùng / Bệnh nhân
| Tính năng | Mô tả |
|---|---|
| **Đăng ký / Đăng nhập** | Tài khoản thường hoặc **đăng nhập bằng Google (OAuth 2.0)** |
| **Chẩn đoán theo triệu chứng** | Nhập triệu chứng bằng tiếng Việt tự nhiên → AI trả về **Top 3 bệnh** có khả năng cao nhất kèm xác suất (35 nhóm bệnh) |
| **Chẩn đoán X-quang** | Upload ảnh X-quang ngực → CNN (MobileNetV2) phân loại **Bình thường / Viêm phổi** |
| **Theo dõi sức khỏe** | Nhập nhịp tim, huyết áp, nhiệt độ, SpO2, nhịp thở, cân nặng, chiều cao → tính **BMI** và **điểm rủi ro (0–100)** theo ngưỡng cá nhân hóa (tuổi, giới tính, thể trạng) |
| **Cảnh báo qua email** | Tự động gửi email khi chỉ số sức khỏe ở mức nguy hiểm |
| **Lịch sử sức khỏe** | Xem lịch sử chỉ số và biểu đồ theo thời gian |
| **AI Chat** | Trợ lý tư vấn sức khỏe dùng LLM (Groq / xAI Grok), có ngữ cảnh từ hồ sơ sức khỏe của người dùng |
| **Hồ sơ cá nhân** | Cập nhật thông tin, đổi mật khẩu |

### 🛠️ Quản trị viên / Lễ tân
| Tính năng | Mô tả |
|---|---|
| **Dashboard thống kê** | Số lượt chẩn đoán, người dùng mới, cảnh báo sức khỏe, người dùng rủi ro cao |
| **Quản lý người dùng** | Xem, tìm kiếm, **reset mật khẩu** (gửi mật khẩu tạm qua email, bắt buộc đổi khi đăng nhập) |
| **Quản lý bệnh nhân** | Thêm / xóa bệnh nhân |
| **Chỉ số sức khỏe** | Xem toàn bộ chỉ số của bệnh nhân |
| **Xuất CSV** | Xuất danh sách người dùng, bệnh nhân, chỉ số sức khỏe, nhật ký |
| **Audit log** | Ghi lại thao tác của quản trị viên |

---

## 🧰 Công nghệ sử dụng

| Thành phần | Công nghệ |
|---|---|
| Backend | **Python 3.11**, Flask 2.3, Flask-Login, Flask-Mail |
| Frontend | Jinja2 Templates, Bootstrap 5, Font Awesome, Chart.js, JavaScript thuần |
| Cơ sở dữ liệu | **MySQL 8+** (PyMySQL) |
| AI / ML | TensorFlow 2.16 / Keras 3, scikit-learn, **PyVi** (tách từ tiếng Việt), NumPy, Pillow |
| LLM Chat | Groq API (`llama-3.1-8b-instant`) hoặc xAI Grok |
| Xác thực | Flask-Login (session), Google OAuth 2.0, PyJWT |

---

## 🏗️ Kiến trúc hệ thống

```
┌────────────────────────┐        ┌──────────────────────────────────────┐
│  Trình duyệt           │  HTTP  │  Flask (app.py)                      │
│  Jinja2 + Bootstrap 5  │◄──────►│  ├─ Routes HTML + API JSON (/api/*)  │
└────────────────────────┘        │  ├─ Flask-Login / Google OAuth       │
                                  │  ├─ Flask-Mail (Gmail SMTP)          │
                                  │  │                                   │
                                  │  ├─ ai_diagnostic_service.py ──► Keras model triệu chứng v3
                                  │  ├─ ai_image_diagnosis.py    ──► Keras CNN X-quang
                                  │  └─ Groq / xAI API (AI Chat)         │
                                  └───────────────┬──────────────────────┘
                                                  │ PyMySQL
                                         ┌────────▼────────┐
                                         │  MySQL          │
                                         │  medical_appointment
                                         └─────────────────┘
```

---

## 📁 Cấu trúc thư mục

```
DATN_CNTT/
├── app.py                        # Ứng dụng Flask chính (routes, auth, DB, API)
├── run.py                        # Script khởi động: tạo DB/bảng + chạy server
├── ai_diagnostic_service.py      # Service chẩn đoán bệnh từ triệu chứng (Keras + PyVi)
├── ai_image_diagnosis.py         # Chẩn đoán viêm phổi từ ảnh X-quang (CNN)
├── load_pneumonia_model.py       # Tiện ích kiểm tra / load model X-quang
├── migrate_db.py                 # Tiện ích xem bảng / quản lý MySQL
├── requirements.txt              # Thư viện Python
├── .env.example                  # Mẫu biến môi trường (copy thành .env)
├── EMAIL_SETUP_GUIDE.md          # Hướng dẫn cấu hình gửi email Gmail
│
├── model triệu chứng v3/         # ✅ Model chẩn đoán triệu chứng đang dùng
│   ├── model_trieu_chung_v3_chong_spam.keras
│   └── label_encoder_v3_chong_spam.pkl
├── model triệu chứng/            # Model phiên bản cũ (tham khảo)
├── model Xquang/                 # ✅ Model X-quang viêm phổi
│   └── pneumonia_model.keras
│
├── data/
│   └── synthetic_symptoms.csv    # Dữ liệu triệu chứng mẫu
├── static/
│   ├── css/style.css
│   ├── js/script.js
│   └── uploads/                  # Ảnh X-quang người dùng tải lên (không commit)
├── templates/                    # Giao diện Jinja2
│   ├── base.html, public_home.html, login.html, register.html
│   ├── dashboard.html, admin_users.html
│   ├── diagnose.html, diagnose_image.html, diagnosis_result.html
│   ├── health.html, health_result.html, health_history.html
│   ├── profile.html, change_password.html
│   └── email_health_alert.html, email_password_reset.html
└── tests/
    └── test_ai_diagnosis.py
```

---

## 💻 Yêu cầu hệ thống

- **Python 3.11** (khuyến nghị; TensorFlow chưa hỗ trợ Python 3.13+)
- **MySQL Server 8.0+** đang chạy
- RAM ≥ 4GB (TensorFlow load 2 model)
- Git
- (Tùy chọn) Tài khoản Gmail có App Password, Groq API key, Google OAuth Client

---

## 🚀 Cài đặt và chạy

### 1. Clone repository

```bash
git clone https://github.com/nguyenducanh1152004/DATN_CNTT.git
cd DATN_CNTT
```

### 2. Tạo môi trường ảo Python 3.11

**Windows:**
```bash
py -3.11 -m venv .venv311
.venv311\Scripts\activate
```

**macOS / Linux:**
```bash
python3.11 -m venv .venv311
source .venv311/bin/activate
```

### 3. Cài đặt thư viện

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Tạo file cấu hình `.env`

```bash
# Windows
copy .env.example .env
# macOS / Linux
cp .env.example .env
```

Mở `.env` và điền tối thiểu **`DB_PASSWORD`** (mật khẩu MySQL) và **`SECRET_KEY`**. Xem chi tiết ở phần [Cấu hình biến môi trường](#-cấu-hình-biến-môi-trường-env).

### 5. Chuẩn bị MySQL

Chỉ cần MySQL đang chạy và tài khoản trong `.env` có quyền tạo database. Khi khởi động, ứng dụng sẽ **tự tạo database `medical_appointment` và toàn bộ bảng**, đồng thời tạo tài khoản mặc định.

### 6. Chạy ứng dụng

```bash
python -X utf8 run.py
```

> `-X utf8` giúp tránh lỗi `UnicodeEncodeError` khi in tiếng Việt/emoji ra console Windows.

Mở trình duyệt: **http://127.0.0.1:5000**

Lần đầu khởi động mất khoảng 15–30 giây để TensorFlow load model.

---

## 🔐 Cấu hình biến môi trường (`.env`)

| Biến | Bắt buộc | Mô tả |
|---|:---:|---|
| `SECRET_KEY` | ✅ | Chuỗi ngẫu nhiên dài để ký session. Tạo bằng: `python -c "import secrets;print(secrets.token_hex(32))"` |
| `DB_HOST` | | Host MySQL (mặc định `localhost`) |
| `DB_PORT` | | Cổng MySQL (mặc định `3306`) |
| `DB_USER` | | User MySQL (mặc định `root`) |
| `DB_PASSWORD` | ✅ | Mật khẩu MySQL |
| `DB_NAME` | | Tên database (mặc định `medical_appointment`) |
| `AI_PROVIDER` | | `groq` (mặc định) hoặc `grok` |
| `GROQ_API_KEY` | ⭕ | Key từ https://console.groq.com, dùng cho AI Chat |
| `GROQ_MODEL` | | Mặc định `llama-3.1-8b-instant` |
| `XAI_API_KEY` | ⭕ | Key xAI nếu dùng `AI_PROVIDER=grok` |
| `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USE_TLS` | | SMTP (mặc định Gmail `smtp.gmail.com:587`) |
| `MAIL_USERNAME` | ⭕ | Địa chỉ Gmail gửi thư |
| `MAIL_PASSWORD` | ⭕ | **App Password** 16 ký tự của Gmail (không phải mật khẩu thường), xem [EMAIL_SETUP_GUIDE.md](EMAIL_SETUP_GUIDE.md) |
| `MAIL_DEFAULT_SENDER` | | Địa chỉ người gửi |
| `GOOGLE_CLIENT_ID` | ⭕ | OAuth Client ID (Google Cloud Console) |
| `GOOGLE_CLIENT_SECRET` | ⭕ | OAuth Client Secret |
| `GOOGLE_REDIRECT_URI` | | Mặc định `http://localhost:5000/auth/google/callback` |
| `XRAY_REQUIRE_TENSORFLOW_MODEL` | | `true`: bắt buộc dùng model TensorFlow thật cho X-quang |

✅ bắt buộc · ⭕ cần cho tính năng tương ứng (AI Chat / Email / Google Login)

---

## 👥 Tài khoản mặc định

Được tạo tự động khi khởi động lần đầu (khi chưa có admin):

| Vai trò | Username | Mật khẩu |
|---|---|---|
| Quản trị viên | `admin` | `admin123` |
| Lễ tân | `reception` | `reception123` |

> 🔒 **Hãy đổi mật khẩu ngay** sau lần đăng nhập đầu tiên nếu triển khai thực tế. Bệnh nhân tự đăng ký tài khoản tại `/register`.

---

## 🤖 Các mô hình AI

### 1. Chẩn đoán bệnh từ triệu chứng (`ai_diagnostic_service.py`)

- **Model:** `model triệu chứng v3/model_trieu_chung_v3_chong_spam.keras` (mạng nơ-ron Keras, nhận text làm đầu vào)
- **Label encoder:** `label_encoder_v3_chong_spam.pkl` (scikit-learn)
- **Pipeline:**
  1. Chuẩn hóa chữ thường
  2. Tách từ tiếng Việt bằng `ViTokenizer` (PyVi)
  3. `model.predict` → vector xác suất (tự chuẩn hóa softmax nếu là logits)
  4. Lấy **Top 3** → `inverse_transform` ra tên bệnh
- **Chống spam:** có lớp `Khong_Phai_Benh` để nhận diện câu nhập không phải triệu chứng.
- **35 nhóm bệnh:** Gout, Lậu, Sởi, Thủy đậu, Trĩ, Covid-19, Cúm, Đau dạ dày, Đau mắt đỏ, Đau nửa đầu, Đau thần kinh tọa, Giang mai, Hạ huyết áp, Hen suyễn, Mất ngủ, Rối loạn tiền đình, Sỏi mật, Sỏi thận, Sốt rét, Sốt xuất huyết, Tăng huyết áp, Thoái hóa khớp, Thoát vị đĩa đệm, Tiểu đường, Trầm cảm, Viêm da dị ứng, Viêm đường tiết niệu, Viêm gan, Viêm họng, Viêm khớp, Viêm phổi, Viêm tai giữa, Viêm tuyến giáp, Viêm xoang.
- Được load **một lần duy nhất** (Singleton, thread-safe).

**Ví dụ:**
```bash
curl -X POST http://127.0.0.1:5000/api/diagnose \
     -H "Content-Type: application/json" \
     -d "{\"symptoms\": \"sốt cao, ho, đau họng, mệt mỏi\"}"
```
```json
{
  "status": "success",
  "label": "Covid19",
  "confidence": 0.9853,
  "top_predictions": [
    {"disease_name": "Covid19",   "probability": 98.53},
    {"disease_name": "Benh_soi",  "probability": 1.22},
    {"disease_name": "Giang_mai", "probability": 0.15}
  ]
}
```

### 2. Phát hiện viêm phổi qua X-quang (`ai_image_diagnosis.py`)

- **Model:** `model Xquang/pneumonia_model.keras` (Transfer learning **MobileNetV2**, huấn luyện trên Google Colab)
- **Đầu vào:** ảnh 224×224 RGB (PNG/JPG/JPEG/GIF/BMP)
- **Đầu ra:** `BÌNH THƯỜNG` / `VIÊM PHỔI` + xác suất + mức độ nghiêm trọng
- Nếu load chuẩn thất bại, module sẽ tự dựng lại kiến trúc và nạp trọng số từ file `.keras`.

### 3. AI Chat tư vấn sức khỏe

- Gọi API **Groq** (OpenAI-compatible) hoặc **xAI Grok**.
- Tự động đính kèm ngữ cảnh: hồ sơ sức khỏe và chỉ số gần nhất của người dùng.
- Lịch sử chat lưu trong bảng `ai_chat_logs`.

---

## 🗄️ Cơ sở dữ liệu

Database **`medical_appointment`** (MySQL, `utf8mb4`). Các bảng được tạo tự động trong `init_db()`:

| Bảng | Mô tả |
|---|---|
| `users` | Tài khoản (username, mật khẩu băm, role: `admin` / `receptionist` / `patient`, Google ID) |
| `patients` | Thông tin bệnh nhân, liên kết `users` |
| `health_profiles` | Hồ sơ sức khỏe: tuổi, giới tính, chiều cao, cân nặng, nhóm máu, tiền sử |
| `health_metrics` | Chỉ số sức khỏe theo ngày + `risk_score` |
| `diagnoses` | Lịch sử chẩn đoán theo triệu chứng |
| `image_diagnoses` | Lịch sử chẩn đoán X-quang |
| `ai_chat_logs` | Lịch sử AI Chat |
| `admin_audit_logs` | Nhật ký thao tác quản trị |

Xem nhanh số dòng mỗi bảng:
```bash
python migrate_db.py
```

---

## 🌐 Danh sách Routes & API

### Trang giao diện (HTML)
| Method | Route | Mô tả | Quyền |
|---|---|---|---|
| GET | `/` | Trang chủ | Công khai |
| GET/POST | `/login`, `/register` | Đăng nhập / Đăng ký | Công khai |
| GET | `/login/google` | Đăng nhập Google | Công khai |
| GET | `/logout` | Đăng xuất | Đã đăng nhập |
| GET | `/diagnose` · POST `/diagnose/submit` | Chẩn đoán triệu chứng | Công khai |
| GET | `/diagnose-image` · POST `/diagnose-image/submit` | Chẩn đoán X-quang | Công khai |
| GET | `/health` · POST `/health/submit` | Theo dõi sức khỏe | Bệnh nhân |
| GET | `/health/history` | Lịch sử sức khỏe | Bệnh nhân |
| GET | `/patient/dashboard` | Dashboard bệnh nhân | Bệnh nhân |
| GET/POST | `/profile`, `/change-password` | Hồ sơ, đổi mật khẩu | Đã đăng nhập |
| GET | `/admin/users` | Trang quản trị | Admin / Lễ tân |
| GET | `/admin/health_metrics` | Chỉ số sức khỏe | Admin / Lễ tân |
| GET | `/admin/audit-logs` | Nhật ký quản trị | Admin |

### API JSON
| Method | Endpoint | Mô tả |
|---|---|---|
| POST | `/api/auth/login` | Đăng nhập (`{username, password}`) |
| POST | `/api/auth/register` | Đăng ký |
| POST | `/api/auth/logout` | Đăng xuất |
| GET | `/api/auth/me` | Thông tin người dùng hiện tại |
| POST | `/api/auth/change-password` | Đổi mật khẩu |
| POST | `/api/diagnose`, `/api/diagnosis/symptom` | Chẩn đoán triệu chứng (`{symptoms}`) |
| POST | `/api/diagnosis/image` | Chẩn đoán X-quang (multipart `xray_image`) |
| POST | `/api/ai/chat` | Gửi tin nhắn AI Chat |
| GET | `/api/ai/chat/history` | Lịch sử chat |
| GET/POST | `/api/health/profile` | Hồ sơ sức khỏe |
| POST | `/api/health/submit` | Gửi chỉ số sức khỏe |
| GET | `/api/health/history` | Lịch sử chỉ số |
| GET | `/api/health/chart-data` | Dữ liệu biểu đồ |
| GET | `/api/dashboard/stats` | Thống kê dashboard |
| GET | `/api/dashboard/alerts` | Cảnh báo |
| GET | `/api/dashboard/reports` | Báo cáo |
| GET | `/api/admin/users` | Danh sách người dùng |
| POST | `/api/admin/users/<id>/reset-password` | Reset mật khẩu |
| GET | `/api/admin/patients` | Danh sách bệnh nhân |
| GET | `/api/admin/patients/export` | Xuất CSV bệnh nhân |
| GET | `/api/admin/health-metrics` | Chỉ số sức khỏe toàn hệ thống |
| GET | `/api/admin/audit-logs` | Nhật ký quản trị |

---

## 🧯 Xử lý sự cố

| Lỗi | Nguyên nhân / Cách khắc phục |
|---|---|
| `UnicodeEncodeError: 'charmap' codec...` | Console Windows không hỗ trợ UTF-8 → chạy `python -X utf8 run.py` |
| `ModuleNotFoundError: tensorflow` | Đang dùng Python 3.13+ → tạo venv bằng **Python 3.11** |
| `pymysql.err.OperationalError (1045)` | Sai `DB_USER` / `DB_PASSWORD` trong `.env` |
| `pymysql.err.OperationalError (2003)` | MySQL chưa chạy hoặc sai `DB_HOST` / `DB_PORT` |
| `InconsistentVersionWarning` (sklearn) | Label encoder được lưu bằng sklearn 1.6.1; cảnh báo không ảnh hưởng kết quả. Có thể cài `scikit-learn==1.6.1` để tắt |
| Không gửi được email | Kiểm tra App Password Gmail, xem [EMAIL_SETUP_GUIDE.md](EMAIL_SETUP_GUIDE.md) |
| AI Chat báo thiếu key | Điền `GROQ_API_KEY` trong `.env` |
| Đăng nhập Google lỗi `redirect_uri_mismatch` | Thêm `GOOGLE_REDIRECT_URI` vào *Authorized redirect URIs* trong Google Cloud Console |
| Model X-quang báo fallback | Kiểm tra file `model Xquang/pneumonia_model.keras` và TensorFlow đã cài |

---

## 🔒 Bảo mật

- Toàn bộ thông tin nhạy cảm (mật khẩu DB, API key, OAuth secret, mật khẩu email) được đọc từ **`.env`**. File này **không được commit** (đã có trong `.gitignore`).
- Ảnh X-quang người dùng tải lên (`static/uploads/`) và file database cục bộ **không được đưa lên repository**.
- Phân quyền theo vai trò: `admin`, `receptionist`, `patient`.
- Tài khoản được reset mật khẩu sẽ bị **bắt buộc đổi mật khẩu** ở lần đăng nhập tiếp theo.

---

## 📄 Giấy phép

Dự án phục vụ mục đích học tập và nghiên cứu (Đồ án tốt nghiệp ngành CNTT).
