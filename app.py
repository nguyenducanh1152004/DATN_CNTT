from flask import Flask, render_template, request, jsonify, redirect, url_for, flash, Response
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_mail import Mail, Message
import pymysql
import pymysql.cursors
import os
import uuid
from datetime import datetime
import hashlib
import csv
import io
import json
import secrets
import string
from urllib import request as urllib_request
from urllib import error as urllib_error
from werkzeug.utils import secure_filename
from functools import wraps
import requests
import jwt
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
app.config['FRONTEND_BASE_URL'] = os.environ.get('FRONTEND_BASE_URL', os.environ.get('FRONTEND_DEV_URL', 'http://localhost:5173'))
app.config['XRAY_REQUIRE_TENSORFLOW_MODEL'] = os.environ.get('XRAY_REQUIRE_TENSORFLOW_MODEL', 'true').lower() == 'true'
app.config['MAIL_SERVER'] = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
app.config['MAIL_PORT'] = int(os.environ.get('MAIL_PORT', '587'))
app.config['MAIL_USE_TLS'] = os.environ.get('MAIL_USE_TLS', 'true').lower() == 'true'
app.config['MAIL_USE_SSL'] = os.environ.get('MAIL_USE_SSL', 'false').lower() == 'true'
app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME')
app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD')
app.config['MAIL_DEFAULT_SENDER'] = os.environ.get('MAIL_DEFAULT_SENDER', app.config['MAIL_USERNAME'])
app.config['AI_PROVIDER'] = os.environ.get('AI_PROVIDER', 'groq')
app.config['XAI_API_KEY'] = os.environ.get('XAI_API_KEY', os.environ.get('GROK_API_KEY'))
app.config['XAI_MODEL'] = os.environ.get('XAI_MODEL', 'grok-2-latest')
app.config['XAI_BASE_URL'] = os.environ.get('XAI_BASE_URL', 'https://api.x.ai/v1/chat/completions')
app.config['GROQ_API_KEY'] = os.environ.get('GROQ_API_KEY')
app.config['GROQ_MODEL'] = os.environ.get('GROQ_MODEL', 'llama-3.1-8b-instant')
app.config['GROQ_BASE_URL'] = os.environ.get('GROQ_BASE_URL', 'https://api.groq.com/openai/v1/chat/completions')

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Vui lòng đăng nhập để tiếp tục.'
login_manager.login_message_category = 'warning'

mail = Mail(app)
diagnostic_service_error = None
try:
    from ai_diagnostic_service import AIDiagnosticService
    diagnostic_service = AIDiagnosticService(model_dir='model triệu chứng v3')
except Exception as exc:
    diagnostic_service = None
    diagnostic_service_error = str(exc)


def get_diagnostic_service():
    """Lazily initialize symptom diagnostic service and retry when dependencies become available."""
    global diagnostic_service, diagnostic_service_error
    if diagnostic_service is not None:
        return diagnostic_service

    try:
        from ai_diagnostic_service import AIDiagnosticService
        diagnostic_service = AIDiagnosticService(model_dir='model triệu chứng v3')
        diagnostic_service_error = None
    except Exception as exc:
        diagnostic_service = None
        diagnostic_service_error = str(exc)
    return diagnostic_service


class User(UserMixin):
    def __init__(self, user_id, username, role, name=None, email=None, phone=None, address=None, date_of_birth=None, gender=None, force_password_change=False, google_id=None):
        self.id = user_id
        self.username = username
        self.role = role
        self.name = name
        self.email = email
        self.phone = phone
        self.address = address
        self.date_of_birth = date_of_birth
        self.gender = gender
        self.force_password_change = bool(force_password_change)
        self.google_id = google_id

@login_manager.user_loader
def load_user(user_id):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('''
        SELECT u.id, u.username, u.role, u.name, u.email, u.phone, u.force_password_change, u.google_id,
               p.address, p.date_of_birth, p.gender
        FROM users u
        LEFT JOIN patients p ON p.user_id = u.id
        WHERE u.id = %s
        LIMIT 1
    ''', (user_id,))
    user = cur.fetchone()
    conn.close()
    if user:
        return User(
            user['id'],
            user['username'],
            user['role'],
            user.get('name'),
            user.get('email'),
            user.get('phone'),
            user.get('address'),
            str(user.get('date_of_birth')) if user.get('date_of_birth') else None,
            user.get('gender'),
            user.get('force_password_change', 0),
            user.get('google_id')
        )
    return None

# Database configuration - MySQL
MYSQL_CONFIG = {
    'host': os.environ.get('DB_HOST', 'localhost'),
    'user': os.environ.get('DB_USER', 'root'),
    'password': os.environ.get('DB_PASSWORD', ''),
    'database': os.environ.get('DB_NAME', 'medical_appointment'),
    'port': int(os.environ.get('DB_PORT', '3306')),
    'charset': 'utf8mb4',
    'cursorclass': pymysql.cursors.DictCursor,
    'autocommit': False
}

def get_db_connection():
    conn = pymysql.connect(**MYSQL_CONFIG)
    return conn

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


def get_request_data():
    """Return JSON body when available, otherwise form data."""
    if request.is_json:
        payload = request.get_json(silent=True)
        if isinstance(payload, dict):
            return payload
    return request.form.to_dict(flat=True)


def serialize_user_row(user_row):
    if not user_row:
        return None
    return {
        'id': user_row.get('id'),
        'username': user_row.get('username'),
        'role': user_row.get('role'),
        'name': user_row.get('name'),
        'email': user_row.get('email'),
        'phone': user_row.get('phone'),
        'force_password_change': bool(user_row.get('force_password_change', 0)),
        'created_at': str(user_row.get('created_at')) if user_row.get('created_at') else None,
    }


def serialize_patient_row(patient_row):
    if not patient_row:
        return None
    return {
        'id': patient_row.get('id'),
        'name': patient_row.get('name'),
        'phone': patient_row.get('phone'),
        'email': patient_row.get('email'),
        'address': patient_row.get('address'),
        'date_of_birth': str(patient_row.get('date_of_birth')) if patient_row.get('date_of_birth') else None,
        'gender': patient_row.get('gender'),
        'user_id': patient_row.get('user_id'),
        'created_at': str(patient_row.get('created_at')) if patient_row.get('created_at') else None,
    }


def api_forbidden(message='Truy cập bị từ chối'):
    return jsonify({'error': message}), 403


def is_api_request():
    return request.path.startswith('/api/')


def frontend_url(path='/'):
    base_url = (app.config.get('FRONTEND_BASE_URL') or '').rstrip('/')
    normalized_path = path if path.startswith('/') else f'/{path}'
    return f'{base_url}{normalized_path}'


def infer_body_form(height_cm, weight_kg):
    """Infer body form from BMI for threshold personalization."""
    if not height_cm or not weight_kg:
        return 'unknown'
    try:
        bmi = float(weight_kg) / ((float(height_cm) / 100.0) ** 2)
    except (TypeError, ValueError, ZeroDivisionError):
        return 'unknown'

    if bmi < 18.5:
        return 'underweight'
    if bmi < 25:
        return 'normal'
    if bmi < 30:
        return 'overweight'
    return 'obese'


def build_personal_thresholds(age=None, gender=None, height_cm=None, weight_kg=None):
    """Return personalized warning thresholds based on age/gender/body form."""
    thresholds = {
        'heart_rate': {
            'low_warn': 60,
            'high_warn': 100,
            'low_danger': 50,
            'high_danger': 120
        },
        'bp': {
            'sys_low_warn': 90,
            'dia_low_warn': 60,
            'sys_high_warn': 130,
            'dia_high_warn': 85,
            'sys_high_danger': 140,
            'dia_high_danger': 90
        },
        'temperature': {
            'low_warn': 36.0,
            'high_warn': 37.5,
            'high_danger': 38.5
        },
        'spo2': {
            'low_warn': 95,
            'low_danger': 90
        },
        'respiratory_rate': {
            'low_warn': 12,
            'high_warn': 20
        }
    }

    body_form = infer_body_form(height_cm, weight_kg)

    age_val = None
    try:
        age_val = int(age) if age is not None else None
    except (TypeError, ValueError):
        age_val = None

    gender_val = (gender or '').strip().lower()

    # Older users: tighter upper bounds to catch trend earlier.
    if age_val is not None and age_val >= 60:
        thresholds['heart_rate']['high_warn'] = 95
        thresholds['bp']['sys_high_warn'] = 128
        thresholds['bp']['dia_high_warn'] = 82
        thresholds['bp']['sys_high_danger'] = 138
        thresholds['bp']['dia_high_danger'] = 88
        thresholds['spo2']['low_warn'] = 94

    # Female resting heart rate can be slightly higher.
    if gender_val in {'nữ', 'nu', 'female', 'f'}:
        thresholds['heart_rate']['high_warn'] = max(102, thresholds['heart_rate']['high_warn'])
        thresholds['heart_rate']['high_danger'] = max(122, thresholds['heart_rate']['high_danger'])
        thresholds['heart_rate']['low_warn'] = min(58, thresholds['heart_rate']['low_warn'])

    # Body-form-based adjustments.
    if body_form in {'overweight', 'obese'}:
        thresholds['bp']['sys_high_warn'] = min(thresholds['bp']['sys_high_warn'], 128)
        thresholds['bp']['dia_high_warn'] = min(thresholds['bp']['dia_high_warn'], 84)
        thresholds['bp']['sys_high_danger'] = min(thresholds['bp']['sys_high_danger'], 138)
        thresholds['bp']['dia_high_danger'] = min(thresholds['bp']['dia_high_danger'], 89)
    elif body_form == 'underweight':
        thresholds['bp']['sys_low_warn'] = max(thresholds['bp']['sys_low_warn'], 95)
        thresholds['bp']['dia_low_warn'] = max(thresholds['bp']['dia_low_warn'], 62)

    thresholds['meta'] = {
        'age': age_val,
        'gender': gender,
        'body_form': body_form
    }
    return thresholds


def body_form_label(body_form):
    labels = {
        'underweight': 'Thiếu cân',
        'normal': 'Cân đối',
        'overweight': 'Thừa cân',
        'obese': 'Béo phì',
        'unknown': 'Chưa xác định'
    }
    return labels.get(body_form, 'Chưa xác định')


def calculate_health_risk_score(metrics, thresholds):
    """Compute a simple health risk score (0-100) from current metrics and personalized thresholds."""
    score = 100

    hr = metrics.get('heart_rate')
    bp_sys = metrics.get('bp_systolic')
    bp_dia = metrics.get('bp_diastolic')
    temp = metrics.get('temperature')
    spo2 = metrics.get('spo2')
    rr = metrics.get('respiratory_rate')
    bmi = metrics.get('bmi')

    hr_thr = thresholds['heart_rate']
    bp_thr = thresholds['bp']
    temp_thr = thresholds['temperature']
    spo2_thr = thresholds['spo2']
    rr_thr = thresholds['respiratory_rate']

    if hr is not None:
        if hr < hr_thr['low_danger'] or hr > hr_thr['high_danger']:
            score -= 28
        elif hr < hr_thr['low_warn'] or hr > hr_thr['high_warn']:
            score -= 14

    if bp_sys is not None and bp_dia is not None:
        if bp_sys >= bp_thr['sys_high_danger'] or bp_dia >= bp_thr['dia_high_danger']:
            score -= 28
        elif bp_sys >= bp_thr['sys_high_warn'] or bp_dia >= bp_thr['dia_high_warn']:
            score -= 14
        elif bp_sys < bp_thr['sys_low_warn'] or bp_dia < bp_thr['dia_low_warn']:
            score -= 10

    if temp is not None:
        if temp > temp_thr['high_danger']:
            score -= 24
        elif temp > temp_thr['high_warn'] or temp < temp_thr['low_warn']:
            score -= 10

    if spo2 is not None:
        if spo2 < spo2_thr['low_danger']:
            score -= 35
        elif spo2 < spo2_thr['low_warn']:
            score -= 16

    if rr is not None and (rr < rr_thr['low_warn'] or rr > rr_thr['high_warn']):
        score -= 10

    if bmi is not None:
        if bmi >= 30:
            score -= 10
        elif bmi < 18.5 or bmi >= 25:
            score -= 5

    score = max(0, min(100, int(round(score))))
    if score < 50:
        level = 'danger'
    elif score < 75:
        level = 'warning'
    else:
        level = 'good'
    return score, level


def send_health_alert_email(recipient_email, patient_name, risk_score, red_flags, alert_level='danger'):
    """Send health alert email to patient when metrics exceed warning/danger thresholds."""
    try:
        if not app.config.get('MAIL_USERNAME'):
            return False

        is_danger = alert_level == 'danger'
        level_title = 'mức đỏ' if is_danger else 'mức cảnh báo'
        subject = f'[Medical Health Tracker] Cảnh báo sức khỏe {level_title}'

        msg = Message(
            subject=subject,
            recipients=[recipient_email],
            html=render_template(
                'email_health_alert.html',
                patient_name=patient_name,
                risk_score=risk_score,
                red_flags=red_flags,
                alert_time=datetime.now().strftime('%d/%m/%Y %H:%M'),
                alert_level=alert_level,
                level_title=level_title,
            ),
            sender=app.config.get('MAIL_DEFAULT_SENDER')
        )
        mail.send(msg)
        return True
    except Exception as e:
        print(f'Health alert email error: {str(e)}')
        return False


def save_ai_chat_message(user_id, role, message, provider=None, mode=None):
    """Persist AI chat message for user history."""
    if not user_id or not message:
        return

    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('SELECT id FROM patients WHERE user_id = %s', (user_id,))
        patient = cur.fetchone()
        patient_id = patient['id'] if patient else None

        cur.execute('''
            INSERT INTO ai_chat_logs (user_id, patient_id, role, message, provider, mode)
            VALUES (%s, %s, %s, %s, %s, %s)
        ''', (user_id, patient_id, role, message[:4000], provider, mode))
        conn.commit()
    except Exception:
        if conn:
            conn.rollback()
    finally:
        if conn:
            conn.close()


def build_user_health_context_for_chat():
    """Build short personalized context for AI assistant when patient is logged in."""
    if not current_user.is_authenticated or current_user.role != 'patient':
        return 'Người dùng chưa đăng nhập tài khoản bệnh nhân.'

    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('SELECT id, name FROM patients WHERE user_id = %s', (current_user.id,))
        patient = cur.fetchone()
        if not patient:
            return 'Không tìm thấy hồ sơ bệnh nhân trong hệ thống.'

        cur.execute('SELECT age, gender, height, weight, medical_history FROM health_profiles WHERE patient_id = %s', (patient['id'],))
        profile = cur.fetchone() or {}

        cur.execute('''
            SELECT heart_rate, bp_systolic, bp_diastolic, temperature, spo2, respiratory_rate, weight, created_at
            FROM health_metrics
            WHERE patient_id = %s
            ORDER BY created_at DESC
            LIMIT 1
        ''', (patient['id'],))
        latest = cur.fetchone() or {}

        cur.execute('''
            SELECT
                AVG(heart_rate) AS avg_hr,
                AVG(bp_systolic) AS avg_sys,
                AVG(bp_diastolic) AS avg_dia,
                AVG(temperature) AS avg_temp,
                AVG(spo2) AS avg_spo2
            FROM health_metrics
            WHERE patient_id = %s AND created_at >= DATE_SUB(NOW(), INTERVAL 7 DAY)
        ''', (patient['id'],))
        avg7 = cur.fetchone() or {}

        thresholds = build_personal_thresholds(
            age=profile.get('age'),
            gender=profile.get('gender'),
            height_cm=profile.get('height'),
            weight_kg=profile.get('weight')
        )

        return (
            f"Tên bệnh nhân: {patient.get('name') or 'N/A'}; "
            f"tuổi: {profile.get('age') or 'N/A'}; giới tính: {profile.get('gender') or 'N/A'}; "
            f"tiền sử bệnh: {profile.get('medical_history') or 'Không có dữ liệu'}. "
            f"Chỉ số mới nhất: HR {latest.get('heart_rate') or 'N/A'} bpm, "
            f"BP {latest.get('bp_systolic') or 'N/A'}/{latest.get('bp_diastolic') or 'N/A'} mmHg, "
            f"Temp {latest.get('temperature') or 'N/A'} C, SpO2 {latest.get('spo2') or 'N/A'}%, "
            f"RR {latest.get('respiratory_rate') or 'N/A'} /phut. "
            f"Trung bình 7 ngày: HR {round(float(avg7.get('avg_hr')), 1) if avg7.get('avg_hr') is not None else 'N/A'}, "
            f"BP {round(float(avg7.get('avg_sys')), 1) if avg7.get('avg_sys') is not None else 'N/A'}/"
            f"{round(float(avg7.get('avg_dia')), 1) if avg7.get('avg_dia') is not None else 'N/A'}, "
            f"Temp {round(float(avg7.get('avg_temp')), 1) if avg7.get('avg_temp') is not None else 'N/A'}, "
            f"SpO2 {round(float(avg7.get('avg_spo2')), 1) if avg7.get('avg_spo2') is not None else 'N/A'}. "
            f"Ngưỡng cá nhân: HR {thresholds['heart_rate']['low_warn']}-{thresholds['heart_rate']['high_warn']}, "
            f"BP cảnh báo cao từ {thresholds['bp']['sys_high_warn']}/{thresholds['bp']['dia_high_warn']}, "
            f"SpO2 thấp dưới {thresholds['spo2']['low_warn']}."
        )
    except Exception:
        return 'Không lấy được ngữ cảnh hồ sơ sức khỏe do lỗi dữ liệu tạm thời.'
    finally:
        if conn:
            conn.close()


def call_grok_chat_completion(user_message, context_text):
    """Call xAI (Grok) API and return assistant reply text."""
    api_key = app.config.get('XAI_API_KEY')
    model = app.config.get('XAI_MODEL', 'grok-2-latest')
    endpoint = app.config.get('XAI_BASE_URL', 'https://api.x.ai/v1/chat/completions')

    if not api_key:
        raise ValueError('Thiếu XAI_API_KEY trong biến môi trường.')

    system_prompt = (
        'Bạn là trợ lý sức khỏe tiếng Việt cho ứng dụng theo dõi sức khỏe. '
        'Trả lời ngắn gọn, dễ hiểu, không kê đơn thuốc cụ thể. '
        'Nếu có dấu hiệu nguy hiểm (SpO2 rất thấp, đau ngực dữ dội, khó thở nặng, sốt cao kéo dài), '
        'hãy ưu tiên khuyên người dùng đi khám/cấp cứu ngay. '
        'Không thay thế chẩn đoán của bác sĩ.'
    )
    user_payload = (
        f'Ngữ cảnh hồ sơ sức khỏe: {context_text}\n\n'
        f'Câu hỏi người dùng: {user_message}'
    )

    payload = {
        'model': model,
        'messages': [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_payload}
        ],
        'temperature': 0.3,
        'max_tokens': 500
    }

    req = urllib_request.Request(
        endpoint,
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'User-Agent': 'MedicalHealthTracker/1.0 (+Flask; Windows)',
            'Authorization': f'Bearer {api_key}'
        },
        method='POST'
    )

    try:
        with urllib_request.urlopen(req, timeout=30) as response:
            raw = response.read().decode('utf-8')
            data = json.loads(raw)
    except urllib_error.HTTPError as e:
        detail = e.read().decode('utf-8', errors='ignore') if hasattr(e, 'read') else str(e)
        raise RuntimeError(f'Lỗi Grok API: HTTP {e.code} - {detail}')
    except urllib_error.URLError as e:
        raise RuntimeError(f'Không kết nối được Grok API: {e.reason}')

    choices = data.get('choices') or []
    if not choices:
        raise RuntimeError('Grok API không trả về nội dung hợp lệ.')

    message = choices[0].get('message') or {}
    content = message.get('content')
    if isinstance(content, list):
        # OpenAI-compatible APIs sometimes return content blocks.
        text_parts = [part.get('text', '') for part in content if isinstance(part, dict)]
        return ' '.join([p for p in text_parts if p]).strip()
    return (content or '').strip()


def call_groq_chat_completion(user_message, context_text):
    """Call Groq API and return assistant reply text."""
    api_key = app.config.get('GROQ_API_KEY')
    model = app.config.get('GROQ_MODEL', 'llama-3.1-8b-instant')
    endpoint = app.config.get('GROQ_BASE_URL', 'https://api.groq.com/openai/v1/chat/completions')

    if not api_key:
        raise ValueError('Thiếu GROQ_API_KEY trong biến môi trường.')

    system_prompt = (
        'Bạn là trợ lý sức khỏe tiếng Việt cho ứng dụng theo dõi sức khỏe. '
        'Trả lời ngắn gọn, dễ hiểu, không kê đơn thuốc cụ thể. '
        'Nếu có dấu hiệu nguy hiểm (SpO2 rất thấp, đau ngực dữ dội, khó thở nặng, sốt cao kéo dài), '
        'hãy ưu tiên khuyên người dùng đi khám/cấp cứu ngay. '
        'Không thay thế chẩn đoán của bác sĩ.'
    )
    user_payload = (
        f'Ngữ cảnh hồ sơ sức khỏe: {context_text}\n\n'
        f'Câu hỏi người dùng: {user_message}'
    )

    payload = {
        'model': model,
        'messages': [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_payload}
        ],
        'temperature': 0.3,
        'max_tokens': 500
    }

    req = urllib_request.Request(
        endpoint,
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'User-Agent': 'MedicalHealthTracker/1.0 (+Flask; Windows)',
            'Authorization': f'Bearer {api_key}'
        },
        method='POST'
    )

    try:
        with urllib_request.urlopen(req, timeout=30) as response:
            raw = response.read().decode('utf-8')
            data = json.loads(raw)
    except urllib_error.HTTPError as e:
        detail = e.read().decode('utf-8', errors='ignore') if hasattr(e, 'read') else str(e)
        raise RuntimeError(f'Lỗi Groq API: HTTP {e.code} - {detail}')
    except urllib_error.URLError as e:
        raise RuntimeError(f'Không kết nối được Groq API: {e.reason}')

    choices = data.get('choices') or []
    if not choices:
        raise RuntimeError('Groq API không trả về nội dung hợp lệ.')

    message = choices[0].get('message') or {}
    content = message.get('content')
    if isinstance(content, list):
        text_parts = [part.get('text', '') for part in content if isinstance(part, dict)]
        return ' '.join([p for p in text_parts if p]).strip()
    return (content or '').strip()


def resolve_ai_provider():
    """Resolve provider and auto-detect common key mismatch cases."""
    provider = (app.config.get('AI_PROVIDER', 'grok') or 'grok').strip().lower()
    xai_key = (app.config.get('XAI_API_KEY') or '').strip()
    groq_key = (app.config.get('GROQ_API_KEY') or '').strip()

    # Common mismatch: user selects grok but key starts with gsk_ (Groq key format).
    if provider == 'grok' and xai_key.startswith('gsk_'):
        return 'groq'

    # If user sets groq without dedicated key but XAI_API_KEY actually stores groq key.
    if provider == 'groq' and not groq_key and xai_key.startswith('gsk_'):
        return 'groq'

    return provider


def log_admin_action(actor_user_id, action, target_type=None, target_id=None, details=None):
    """Write admin/staff actions to audit table."""
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('''
            INSERT INTO admin_audit_logs (actor_user_id, action, target_type, target_id, details)
            VALUES (%s, %s, %s, %s, %s)
        ''', (actor_user_id, action, target_type, target_id, details))
        conn.commit()
    except Exception:
        if conn:
            conn.rollback()
    finally:
        if conn:
            conn.close()

def send_password_reset_email(recipient_email, username, temp_password):
    """Send temporary password via email. Returns True if successful, False otherwise."""
    try:
        if not app.config.get('MAIL_USERNAME'):
            print("⚠️  Email not configured (no MAIL_USERNAME). Skipping email send.")
            return False
        
        msg = Message(
            subject='[Medical Health Tracker] Mật khẩu tạm thời đã được reset',
            recipients=[recipient_email],
            html=render_template('email_password_reset.html', 
                                username=username, 
                                temp_password=temp_password),
            sender=app.config.get('MAIL_DEFAULT_SENDER')
        )
        mail.send(msg)
        print(f"✅ Email sent successfully to {recipient_email}")
        return True
    except Exception as e:
        print(f"❌ Error sending email to {recipient_email}: {str(e)}")
        return False

def init_db():
    """Initialize database with tables"""
    # First create the database if it doesn't exist
    temp_conn = pymysql.connect(host=MYSQL_CONFIG['host'], user=MYSQL_CONFIG['user'], 
                                 password=MYSQL_CONFIG['password'], port=MYSQL_CONFIG['port'],
                                 charset='utf8mb4')
    temp_cur = temp_conn.cursor()
    temp_cur.execute(f"CREATE DATABASE IF NOT EXISTS `{MYSQL_CONFIG['database']}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
    temp_conn.commit()
    temp_conn.close()

    conn = get_db_connection()
    cur = conn.cursor()
    
    # Create tables
    cur.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INT AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(100) UNIQUE NOT NULL,
            password VARCHAR(255) NOT NULL,
            role VARCHAR(50) NOT NULL,
            force_password_change TINYINT(1) NOT NULL DEFAULT 0,
            name VARCHAR(200),
            phone VARCHAR(50),
            email VARCHAR(200),
            google_id VARCHAR(255),
            google_email VARCHAR(200),
            google_linked_at TIMESTAMP NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    ''')

    cur.execute('''
        CREATE TABLE IF NOT EXISTS admin_audit_logs (
            id INT AUTO_INCREMENT PRIMARY KEY,
            actor_user_id INT,
            action VARCHAR(120) NOT NULL,
            target_type VARCHAR(60),
            target_id INT,
            details TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (actor_user_id) REFERENCES users (id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    ''')

    # Backward-compatible upgrade for existing DBs (works across MySQL variants).
    cur.execute("SHOW COLUMNS FROM users LIKE 'force_password_change'")
    has_force_password_change = cur.fetchone() is not None
    if not has_force_password_change:
        cur.execute('ALTER TABLE users ADD COLUMN force_password_change TINYINT(1) NOT NULL DEFAULT 0')
    
    # Add Google OAuth columns if not exist
    cur.execute("SHOW COLUMNS FROM users LIKE 'google_id'")
    has_google_id = cur.fetchone() is not None
    if not has_google_id:
        cur.execute('ALTER TABLE users ADD COLUMN google_id VARCHAR(255) NULL')
        cur.execute('ALTER TABLE users ADD COLUMN google_email VARCHAR(200) NULL')
        cur.execute('ALTER TABLE users ADD COLUMN google_linked_at TIMESTAMP NULL')
    
    cur.execute('''
        CREATE TABLE IF NOT EXISTS patients (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(200) NOT NULL,
            phone VARCHAR(50),
            email VARCHAR(200),
            address TEXT,
            date_of_birth DATE,
            gender VARCHAR(20),
            user_id INT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    ''')
    
    # Bảng lưu kết quả chẩn đoán (AI)
    cur.execute('''
        CREATE TABLE IF NOT EXISTS diagnoses (
            id INT AUTO_INCREMENT PRIMARY KEY,
            patient_id INT,
            name VARCHAR(200),
            email VARCHAR(200),
            symptoms TEXT,
            predicted VARCHAR(500),
            confidence DOUBLE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (patient_id) REFERENCES patients (id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    ''')
    
    # Bảng hồ sơ sức khỏe cá nhân
    cur.execute('''
        CREATE TABLE IF NOT EXISTS health_profiles (
            id INT AUTO_INCREMENT PRIMARY KEY,
            patient_id INT UNIQUE,
            age INT,
            gender VARCHAR(20),
            height DOUBLE,
            weight DOUBLE,
            blood_type VARCHAR(10),
            medical_history TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            FOREIGN KEY (patient_id) REFERENCES patients (id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    ''')

    # Bảng lưu chỉ số sức khỏe hàng ngày
    cur.execute('''
        CREATE TABLE IF NOT EXISTS health_metrics (
            id INT AUTO_INCREMENT PRIMARY KEY,
            patient_id INT,
            weight DOUBLE,
            height DOUBLE,
            bp_systolic INT,
            bp_diastolic INT,
            heart_rate INT,
            temperature DOUBLE,
            spo2 DOUBLE,
            respiratory_rate INT,
            risk_score INT,
            symptoms TEXT,
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (patient_id) REFERENCES patients (id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    ''')

    cur.execute('''
        CREATE TABLE IF NOT EXISTS ai_chat_logs (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT,
            patient_id INT,
            role VARCHAR(20) NOT NULL,
            message TEXT NOT NULL,
            provider VARCHAR(40),
            mode VARCHAR(20),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id),
            FOREIGN KEY (patient_id) REFERENCES patients (id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    ''')

    cur.execute("SHOW COLUMNS FROM health_metrics LIKE 'risk_score'")
    has_risk_score = cur.fetchone() is not None
    if not has_risk_score:
        cur.execute('ALTER TABLE health_metrics ADD COLUMN risk_score INT NULL')
    
    # Bảng lưu kết quả chẩn đoán hình ảnh
    cur.execute('''
        CREATE TABLE IF NOT EXISTS image_diagnoses (
            id INT AUTO_INCREMENT PRIMARY KEY,
            patient_id INT,
            name VARCHAR(200),
            email VARCHAR(200),
            image_path VARCHAR(500),
            result VARCHAR(200),
            confidence DOUBLE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (patient_id) REFERENCES patients (id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    ''')
    
    # Insert default users
    cur.execute("SELECT COUNT(*) as cnt FROM users WHERE role = 'admin'")
    if cur.fetchone()['cnt'] == 0:
        admin_password = hash_password('admin123')
        reception_password = hash_password('reception123')
        
        cur.execute(
            "INSERT INTO users (username, password, role, name, force_password_change) VALUES (%s, %s, %s, %s, %s)",
            ('admin', admin_password, 'admin', 'Quản Trị Viên', 0)
        )
        cur.execute(
            "INSERT INTO users (username, password, role, name, force_password_change) VALUES (%s, %s, %s, %s, %s)",
            ('reception', reception_password, 'receptionist', 'Nhân Viên Lễ Tân', 0)
        )
        print("✅ Đã thêm user mặc định")
    
    conn.commit()
    conn.close()

def check_users():
    """Kiểm tra users trong database"""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT * FROM users')
    users = cur.fetchall()
    print("=== USERS IN DATABASE ===")
    for user in users:
        print(f"ID: {user['id']}, Username: {user['username']}, Role: {user['role']}, Name: {user['name']}")
    conn.close()

# ==================== DECORATORS PHÂN QUYỀN ====================

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            if is_api_request():
                return jsonify({'error': 'Vui lòng đăng nhập để tiếp tục.'}), 401
            return redirect(url_for('login'))
        if current_user.role != 'admin':
            if is_api_request():
                return api_forbidden('Bạn không có quyền truy cập endpoint này!')
            flash('Bạn không có quyền truy cập trang này!', 'error')
            return redirect(url_for('home'))
        return f(*args, **kwargs)
    return decorated_function

def staff_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            if is_api_request():
                return jsonify({'error': 'Vui lòng đăng nhập để tiếp tục.'}), 401
            return redirect(url_for('login'))
        if current_user.role not in ['admin', 'receptionist']:
            if is_api_request():
                return api_forbidden('Bạn không có quyền truy cập endpoint này!')
            flash('Bạn không có quyền truy cập trang này!', 'error')
            return redirect(url_for('home'))
        return f(*args, **kwargs)
    return decorated_function

def patient_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            if is_api_request():
                return jsonify({'error': 'Vui lòng đăng nhập để tiếp tục.'}), 401
            return redirect(url_for('login'))
        if current_user.role != 'patient':
            if is_api_request():
                return api_forbidden('Endpoint này chỉ dành cho bệnh nhân.')
            flash('Bạn không có quyền truy cập trang này!', 'error')
            return redirect(url_for('home'))
        return f(*args, **kwargs)
    return decorated_function


@app.before_request
def enforce_password_change():
    """If flagged, users must change password before accessing other routes."""
    allowed = {'change_password', 'logout', 'static'}
    if current_user.is_authenticated and getattr(current_user, 'force_password_change', False):
        endpoint = request.endpoint or ''
        if endpoint not in allowed:
            if is_api_request():
                return jsonify({
                    'error': 'Bạn cần đổi mật khẩu mặc định trước khi tiếp tục.',
                    'force_password_change': True,
                    'redirect': '/change-password'
                }), 403
            flash('Bạn cần đổi mật khẩu mặc định trước khi tiếp tục.', 'warning')
            return redirect(url_for('change_password'))

# ==================== ROUTES CÔNG KHAI ====================

@app.route('/')
def index():
    """Trang chủ công khai"""
    if current_user.is_authenticated:
        if current_user.role == 'patient':
            return redirect('/patient/dashboard')
        return render_template('public_home.html')
    return render_template('public_home.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    """Đăng ký tài khoản bệnh nhân"""
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        confirm_password = request.form['confirm_password']
        name = request.form['name']
        phone = request.form['phone']
        email = request.form['email']
        
        if password != confirm_password:
            flash('Mật khẩu xác nhận không khớp!', 'error')
            return render_template('register.html')
        
        if len(password) < 6:
            flash('Mật khẩu phải có ít nhất 6 ký tự!', 'error')
            return render_template('register.html')
        
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            # Kiểm tra username đã tồn tại chưa
            cur.execute('SELECT id FROM users WHERE username = %s', (username,))
            existing_user = cur.fetchone()
            
            if existing_user:
                flash('Tên đăng nhập đã tồn tại!', 'error')
                conn.close()
                return render_template('register.html')
            
            # Thêm user mới
            hashed_password = hash_password(password)
            
            cur.execute('''
                INSERT INTO users (username, password, role, name, phone, email)
                VALUES (%s, %s, 'patient', %s, %s, %s)
            ''', (username, hashed_password, name, phone, email))
            
            user_id = cur.lastrowid
            
            # Thêm vào bảng patients
            cur.execute('''
                INSERT INTO patients (name, phone, email, user_id)
                VALUES (%s, %s, %s, %s)
            ''', (name, phone, email, user_id))
            
            conn.commit()
            conn.close()
            
            flash('Đăng ký tài khoản thành công! Vui lòng đăng nhập.', 'success')
            return redirect(url_for('login'))
            
        except Exception as e:
            conn.close()
            flash(f'Lỗi khi đăng ký: {str(e)}', 'error')

    return render_template('register.html')

# ============= GOOGLE OAUTH HELPERS =============
def verify_google_token(token):
    """
    Verify Google ID token and return user info.
    """
    try:
        import urllib.request
        import json
        
        # Get Google's public keys
        url = 'https://www.googleapis.com/oauth2/v1/tokeninfo?id_token=' + token
        response = urllib.request.urlopen(url)
        token_info = json.loads(response.read())
        
        # Verify that the token is for our app
        if token_info.get('aud') != os.environ.get('GOOGLE_CLIENT_ID'):
            return None
        
        return token_info
    except Exception as e:
        print(f"Google token verification failed: {e}")
        return None

def get_google_user_info(access_token):
    """
    Get user info from Google using access token.
    """
    try:
        headers = {'Authorization': f'Bearer {access_token}'}
        response = requests.get(
            'https://www.googleapis.com/oauth2/v2/userinfo',
            headers=headers
        )
        return response.json()
    except Exception as e:
        print(f"Failed to get Google user info: {e}")
        return None

@app.route('/login/google')
def login_google():
    """
    Redirect to Google OAuth login.
    """
    google_client_id = os.environ.get('GOOGLE_CLIENT_ID')
    redirect_uri = os.environ.get('GOOGLE_REDIRECT_URI', 'http://localhost:5000/auth/google/callback')
    scope = 'openid email profile'
    
    google_auth_url = f"https://accounts.google.com/o/oauth2/v2/auth?client_id={google_client_id}&redirect_uri={redirect_uri}&response_type=code&scope={scope}"
    return redirect(google_auth_url)

@app.route('/auth/google/callback')
def google_callback():
    """
    Handle Google OAuth callback.
    """
    code = request.args.get('code')
    
    if not code:
        flash('Google login failed: no code received', 'error')
        return redirect('/login')
    
    # Exchange code for token
    try:
        token_url = 'https://oauth2.googleapis.com/token'
        token_data = {
            'code': code,
            'client_id': os.environ.get('GOOGLE_CLIENT_ID'),
            'client_secret': os.environ.get('GOOGLE_CLIENT_SECRET'),
            'redirect_uri': os.environ.get('GOOGLE_REDIRECT_URI', 'http://localhost:5000/auth/google/callback'),
            'grant_type': 'authorization_code'
        }
        
        token_response = requests.post(token_url, data=token_data)
        tokens = token_response.json()
        
        if 'error' in tokens:
            flash(f'Google login failed: {tokens.get("error_description", "Unknown error")}', 'error')
            return redirect('/login')
        
        # Get user info
        userinfo_url = 'https://www.googleapis.com/oauth2/v2/userinfo'
        headers = {'Authorization': f'Bearer {tokens.get("access_token")}'}
        userinfo_response = requests.get(userinfo_url, headers=headers)
        user_info = userinfo_response.json()
        
        google_id = user_info.get('id')
        google_email = user_info.get('email')
        google_name = user_info.get('name')
        
        if not google_id or not google_email:
            flash('Google login failed: missing required information', 'error')
            return redirect('/login')
        
        conn = get_db_connection()
        cur = conn.cursor()
        
        # Check if user already linked with this Google ID
        cur.execute('SELECT * FROM users WHERE google_id = %s', (google_id,))
        user = cur.fetchone()
        
        if user:
            # User already exists with this Google ID, just login
            user_obj = User(
                user['id'],
                user['username'],
                user['role'],
                user.get('name'),
                user.get('email'),
                user.get('phone'),
                None,
                None,
                None,
                user.get('force_password_change', 0),
                user.get('google_id')
            )
            login_user(user_obj)
            flash(f'Đăng nhập bằng Google thành công! Chào mừng {google_name}', 'success')
            
            if user.get('force_password_change', 0):
                return redirect('/change-password')
            
            if user['role'] == 'patient':
                return redirect('/patient/dashboard')
            return redirect('/home')
        
        # Check if email already exists
        cur.execute('SELECT * FROM users WHERE email = %s', (google_email,))
        existing_user = cur.fetchone()
        
        if existing_user:
            # Email exists but not linked to Google. Ask user to link it.
            flash('Email này đã tồn tại. Vui lòng liên kết Google trong hồ sơ hoặc đăng nhập bằng mật khẩu.', 'info')
            conn.close()
            return redirect('/login')
        
        # Create new user with Google
        try:
            # Generate unique username from email
            base_username = google_email.split('@')[0]
            username = base_username
            counter = 1
            
            while True:
                cur.execute('SELECT id FROM users WHERE username = %s', (username,))
                if not cur.fetchone():
                    break
                username = f"{base_username}{counter}"
                counter += 1
            
            # Create user with Google info
            cur.execute('''
                INSERT INTO users (username, password, role, name, email, google_id, google_email, google_linked_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ''', (
                username,
                hash_password(secrets.token_urlsafe(32)),  # Generate random password since using Google
                'patient',
                google_name,
                google_email,
                google_id,
                google_email,
                datetime.now()
            ))
            conn.commit()
            
            user_id = cur.lastrowid
            
            # Create patient record
            cur.execute('''
                INSERT INTO patients (name, email, user_id)
                VALUES (%s, %s, %s)
            ''', (google_name, google_email, user_id))
            conn.commit()
            conn.close()
            
            # Login the new user
            user_obj = User(
                user_id,
                username,
                'patient',
                google_name,
                google_email,
                None,
                None,
                None,
                None,
                False,
                google_id
            )
            login_user(user_obj)
            flash(f'Tài khoản Google mới được tạo thành công! Chào mừng {google_name}', 'success')
            return redirect('/patient/dashboard')
            
        except Exception as e:
            conn.rollback()
            conn.close()
            flash(f'Lỗi khi tạo tài khoản Google: {str(e)}', 'error')
            return redirect('/login')
            
    except Exception as e:
        print(f"Google OAuth error: {e}")
        flash(f'Lỗi đăng nhập Google: {str(e)}', 'error')
        return redirect('/login')

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Đăng nhập cho cả admin và bệnh nhân"""
    if current_user.is_authenticated:
        return redirect('/home')
        
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        hashed_password = hash_password(password)
        
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            'SELECT * FROM users WHERE username = %s AND password = %s', 
            (username, hashed_password)
        )
        user = cur.fetchone()
        conn.close()
        
        if user:
            user_obj = User(
                user['id'], user['username'], user['role'], user.get('name'),
                user.get('email'), user.get('phone'), None, None, None,
                user.get('force_password_change', 0)
            )
            login_user(user_obj)
            flash(f'Đăng nhập thành công! Chào mừng {user["name"]}', 'success')

            if user.get('force_password_change', 0):
                return redirect('/change-password')
            
            # Redirect dựa trên role
            if user['role'] == 'patient':
                return redirect('/patient/dashboard')
            return redirect('/home')
        else:
            flash('Tên đăng nhập hoặc mật khẩu không đúng!', 'error')

    return render_template('login.html')


@app.route('/api/auth/me', methods=['GET'])
def api_auth_me():
    if not current_user.is_authenticated:
        return jsonify({'authenticated': False, 'user': None}), 401

    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('''
            SELECT u.id, u.username, u.role, u.name, u.email, u.phone, u.force_password_change,
                   p.address, p.date_of_birth, p.gender
            FROM users u
            LEFT JOIN patients p ON p.user_id = u.id
            WHERE u.id = %s
            LIMIT 1
        ''', (current_user.id,))
        user = cur.fetchone() or {}
        return jsonify({
            'authenticated': True,
            'user': {
                'id': user.get('id'),
                'username': user.get('username'),
                'role': user.get('role'),
                'name': user.get('name'),
                'email': user.get('email'),
                'phone': user.get('phone'),
                'address': user.get('address'),
                'date_of_birth': str(user.get('date_of_birth')) if user.get('date_of_birth') else None,
                'gender': user.get('gender'),
                'force_password_change': bool(user.get('force_password_change', 0)),
            }
        })
    finally:
        if conn:
            conn.close()


@app.route('/api/patient/profile', methods=['GET'])
@login_required
def api_patient_profile():
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('''
            SELECT p.*, u.username, u.email AS user_email, u.phone AS user_phone
            FROM patients p
            LEFT JOIN users u ON u.id = p.user_id
            WHERE p.user_id = %s
            LIMIT 1
        ''', (current_user.id,))
        patient = cur.fetchone()
        return jsonify({
            'success': True,
            'profile': serialize_patient_row(patient) if patient else None,
        })
    finally:
        if conn:
            conn.close()


@app.route('/api/auth/login', methods=['POST'])
def api_auth_login():
    data = get_request_data()
    username = (data.get('username') or '').strip()
    password = data.get('password') or ''

    if not username or not password:
        return jsonify({'error': 'Thiếu username hoặc password.'}), 400

    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            'SELECT * FROM users WHERE username = %s AND password = %s',
            (username, hash_password(password))
        )
        user = cur.fetchone()
        if not user:
            return jsonify({'error': 'Tên đăng nhập hoặc mật khẩu không đúng!'}), 401

        user_obj = User(
            user['id'],
            user['username'],
            user['role'],
            name=user.get('name'),
            email=user.get('email'),
            phone=user.get('phone'),
            force_password_change=user.get('force_password_change', 0)
        )
        login_user(user_obj)

        redirect_to = '/patient/dashboard' if user['role'] == 'patient' else '/admin/users?tab=overview'
        return jsonify({
            'success': True,
            'authenticated': True,
            'user': serialize_user_row(user),
            'redirect': redirect_to
        })
    finally:
        if conn:
            conn.close()


@app.route('/api/auth/register', methods=['POST'])
def api_auth_register():
    data = get_request_data()
    username = (data.get('username') or '').strip()
    password = data.get('password') or ''
    confirm_password = data.get('confirm_password') or data.get('password_confirmation') or ''
    name = (data.get('name') or '').strip()
    phone = (data.get('phone') or '').strip()
    email = (data.get('email') or '').strip()

    if not username or not password or not name:
        return jsonify({'error': 'Vui lòng nhập đầy đủ thông tin bắt buộc.'}), 400

    if password != confirm_password:
        return jsonify({'error': 'Mật khẩu xác nhận không khớp!'}), 400

    if len(password) < 6:
        return jsonify({'error': 'Mật khẩu phải có ít nhất 6 ký tự!'}), 400

    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('SELECT id FROM users WHERE username = %s', (username,))
        if cur.fetchone():
            return jsonify({'error': 'Tên đăng nhập đã tồn tại!'}), 409

        hashed_password = hash_password(password)
        cur.execute('''
            INSERT INTO users (username, password, role, name, phone, email)
            VALUES (%s, %s, 'patient', %s, %s, %s)
        ''', (username, hashed_password, name, phone, email))
        user_id = cur.lastrowid

        cur.execute('''
            INSERT INTO patients (name, phone, email, user_id)
            VALUES (%s, %s, %s, %s)
        ''', (name, phone, email, user_id))
        conn.commit()

        cur.execute('SELECT * FROM users WHERE id = %s', (user_id,))
        user = cur.fetchone()
        return jsonify({
            'success': True,
            'user': serialize_user_row(user),
            'message': 'Đăng ký tài khoản thành công.'
        }), 201
    except Exception as e:
        conn.rollback()
        return jsonify({'error': f'Lỗi khi đăng ký: {str(e)}'}), 500
    finally:
        if conn:
            conn.close()


@app.route('/api/auth/logout', methods=['POST', 'GET'])
def api_auth_logout():
    if current_user.is_authenticated:
        logout_user()
    return jsonify({'success': True, 'message': 'Đã đăng xuất thành công!'}), 200


@app.route('/logout', methods=['GET', 'POST'])
def logout():
    """Đăng xuất"""
    if current_user.is_authenticated:
        logout_user()
    flash('Đã đăng xuất thành công!', 'success')
    return redirect('/login')


@app.route('/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    """Change password (required for default accounts on first login)."""
    if request.method == 'POST':
        current_password = request.form.get('current_password', '')
        new_password = request.form.get('new_password', '')
        confirm_password = request.form.get('confirm_password', '')

        if new_password != confirm_password:
            flash('Mật khẩu xác nhận không khớp.', 'error')
            return render_template('change_password.html')

        if len(new_password) < 6:
            flash('Mật khẩu mới phải có ít nhất 6 ký tự.', 'error')
            return render_template('change_password.html')

        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute('SELECT password FROM users WHERE id = %s', (current_user.id,))
            row = cur.fetchone()
            if not row:
                flash('Không tìm thấy tài khoản.', 'error')
                return redirect('/login')

            if hash_password(current_password) != row['password']:
                flash('Mật khẩu hiện tại không đúng.', 'error')
                return render_template('change_password.html')

            cur.execute('''
                UPDATE users
                SET password = %s, force_password_change = 0
                WHERE id = %s
            ''', (hash_password(new_password), current_user.id))
            conn.commit()
            log_admin_action(current_user.id, 'change_password', 'user', current_user.id, 'Self password changed')
            flash('Đổi mật khẩu thành công!', 'success')
            return redirect('/')
        except Exception as e:
            conn.rollback()
            flash(f'Lỗi khi đổi mật khẩu: {str(e)}', 'error')
        finally:
            conn.close()

    return render_template('change_password.html')


@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    """Profile page"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute('''
            SELECT u.id, u.username, u.role, u.name, u.email, u.phone, u.force_password_change,
                   p.id AS patient_id, p.name AS patient_name, p.phone AS patient_phone,
                   p.email AS patient_email, p.address, p.date_of_birth, p.gender
            FROM users u
            LEFT JOIN patients p ON p.user_id = u.id
            WHERE u.id = %s
            LIMIT 1
        ''', (current_user.id,))
        profile_row = cur.fetchone() or {}
    finally:
        conn.close()

    def choose_value(*values):
        for value in values:
            if value is not None and value != '':
                return value
        return ''

    profile = {
        'name': choose_value(profile_row.get('patient_name'), profile_row.get('name'), current_user.name),
        'email': choose_value(profile_row.get('patient_email'), profile_row.get('email'), current_user.email),
        'phone': choose_value(profile_row.get('patient_phone'), profile_row.get('phone'), current_user.phone),
        'address': choose_value(profile_row.get('address'), current_user.address),
        'date_of_birth': choose_value(profile_row.get('date_of_birth'), current_user.date_of_birth),
        'gender': choose_value(profile_row.get('gender'), current_user.gender),
        'username': profile_row.get('username') or current_user.username,
        'role': profile_row.get('role') or current_user.role,
    }

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip()
        phone = request.form.get('phone', '').strip()
        address = request.form.get('address', '').strip()
        date_of_birth = request.form.get('date_of_birth', '').strip() or None
        gender = request.form.get('gender', '').strip() or None
        
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute('''
                UPDATE users
                SET name = %s, email = %s, phone = %s
                WHERE id = %s
            ''', (name, email, phone, current_user.id))

            cur.execute('SELECT id FROM patients WHERE user_id = %s LIMIT 1', (current_user.id,))
            patient_row = cur.fetchone()
            if patient_row:
                cur.execute('''
                    UPDATE patients
                    SET name = %s, phone = %s, email = %s, address = %s, date_of_birth = %s, gender = %s
                    WHERE user_id = %s
                ''', (name, phone, email, address or None, date_of_birth, gender, current_user.id))
            elif current_user.role == 'patient':
                cur.execute('''
                    INSERT INTO patients (name, phone, email, address, date_of_birth, gender, user_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                ''', (name, phone, email, address or None, date_of_birth, gender, current_user.id))

            conn.commit()
            conn.close()
            
            # Update current_user object
            current_user.name = name
            current_user.email = email
            current_user.phone = phone
            current_user.address = address
            current_user.date_of_birth = date_of_birth
            current_user.gender = gender
            current_user.address = address
            current_user.date_of_birth = date_of_birth
            current_user.gender = gender
            
            flash('Cập nhật hồ sơ thành công!', 'success')
            return redirect('/profile')
        except Exception as e:
            if 'conn' in locals():
                conn.close()
            flash(f'Lỗi khi cập nhật: {str(e)}', 'error')
    
    return render_template('profile.html', profile=profile)


@app.route('/admin/users', methods=['GET'])
@staff_required
def admin_users():
    """Comprehensive admin/staff management page based on MySQL relations."""
    is_admin = current_user.role == 'admin'
    active_tab = (request.args.get('tab') or 'overview').strip().lower()
    q = (request.args.get('q') or '').strip()
    role_filter = (request.args.get('role') or '').strip().lower()

    admin_tabs = ['overview', 'users', 'patients', 'metrics', 'diagnoses', 'chats', 'audit']
    staff_tabs = ['overview', 'patients', 'metrics', 'diagnoses', 'chats']
    allowed_tabs = admin_tabs if is_admin else staff_tabs
    if active_tab not in allowed_tabs:
        active_tab = 'overview'

    conn = get_db_connection()
    try:
        cur = conn.cursor()

        cur.execute('''
            SELECT TABLE_NAME, COLUMN_NAME
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = %s
              AND TABLE_NAME IN ('users', 'patients', 'health_profiles', 'health_metrics', 'diagnoses', 'image_diagnoses', 'ai_chat_logs', 'admin_audit_logs')
        ''', (MYSQL_CONFIG['database'],))
        table_columns = {}
        for row in cur.fetchall():
            table_columns.setdefault(row['TABLE_NAME'], set()).add(row['COLUMN_NAME'])

        def has_col(table_name, col_name):
            return col_name in table_columns.get(table_name, set())

        cur.execute('SELECT role, COUNT(*) AS cnt FROM users GROUP BY role')
        role_counts = {'admin': 0, 'receptionist': 0, 'patient': 0}
        for row in cur.fetchall():
            role_counts[row['role']] = int(row['cnt'])

        cur.execute('SELECT COUNT(*) AS cnt FROM patients')
        patient_count = int(cur.fetchone()['cnt'])
        cur.execute('SELECT COUNT(*) AS cnt FROM health_profiles')
        profile_count = int(cur.fetchone()['cnt'])
        cur.execute('SELECT COUNT(*) AS cnt FROM health_metrics')
        health_metric_count = int(cur.fetchone()['cnt'])
        cur.execute('SELECT COUNT(*) AS cnt FROM diagnoses')
        diagnosis_count = int(cur.fetchone()['cnt'])
        cur.execute('SELECT COUNT(*) AS cnt FROM image_diagnoses')
        image_diagnosis_count = int(cur.fetchone()['cnt'])
        cur.execute('SELECT COUNT(*) AS cnt FROM ai_chat_logs')
        ai_chat_count = int(cur.fetchone()['cnt'])
        cur.execute('SELECT COUNT(*) AS cnt FROM admin_audit_logs')
        audit_count = int(cur.fetchone()['cnt'])

        cur.execute('''
            SELECT ROUND(AVG(risk_score), 1) AS avg_score
            FROM health_metrics
            WHERE risk_score IS NOT NULL
        ''')
        avg_risk_score = cur.fetchone().get('avg_score')

        cur.execute('''
            SELECT COUNT(*) AS cnt
            FROM health_metrics
            WHERE risk_score IS NOT NULL AND risk_score < 60
        ''')
        high_risk_count = int(cur.fetchone()['cnt'])

        users = []
        users_total = 0
        if is_admin:
            where_parts = []
            params = []
            if q:
                like_q = f"%{q}%"
                where_parts.append('(u.username LIKE %s OR u.name LIKE %s OR u.email LIKE %s)')
                params.extend([like_q, like_q, like_q])
            if role_filter in ['admin', 'receptionist', 'patient']:
                where_parts.append('u.role = %s')
                params.append(role_filter)

            where_clause = ('WHERE ' + ' AND '.join(where_parts)) if where_parts else ''

            cur.execute(f'SELECT COUNT(*) AS cnt FROM users u {where_clause}', params)
            users_total = int(cur.fetchone()['cnt'])
            cur.execute(f'''
                SELECT u.id, u.username, u.role, u.name, u.phone, u.email, u.force_password_change, u.created_at,
                       p.id AS patient_id
                FROM users u
                LEFT JOIN patients p ON p.user_id = u.id
                {where_clause}
                ORDER BY u.created_at DESC
                LIMIT 100
            ''', params)
            users = cur.fetchall()

        patient_params = []
        patient_where = ''
        if q:
            patient_like = f"%{q}%"
            patient_where = 'WHERE (p.name LIKE %s OR p.phone LIKE %s OR p.email LIKE %s OR u.username LIKE %s)'
            patient_params = [patient_like, patient_like, patient_like, patient_like]

        patient_address_col = 'p.address' if has_col('patients', 'address') else 'NULL'
        patient_dob_col = 'p.date_of_birth' if has_col('patients', 'date_of_birth') else 'NULL'
        patient_gender_col = 'p.gender' if has_col('patients', 'gender') else 'NULL'
        cur.execute(f'''
            SELECT p.id, p.name, p.phone, p.email,
                   {patient_address_col} AS address,
                   {patient_dob_col} AS date_of_birth,
                   {patient_gender_col} AS gender,
                   p.user_id, p.created_at, u.username
            FROM patients p
            LEFT JOIN users u ON p.user_id = u.id
            {patient_where}
            ORDER BY p.created_at DESC
            LIMIT 100
        ''', patient_params)
        patients = cur.fetchall()

        metric_params = []
        metric_where = ''
        if q:
            metric_like = f"%{q}%"
            notes_search_col = 'h.notes' if has_col('health_metrics', 'notes') else "''"
            metric_where = f'WHERE (p.name LIKE %s OR h.symptoms LIKE %s OR {notes_search_col} LIKE %s)'
            metric_params = [metric_like, metric_like, metric_like]

        metric_bp_sys_col = 'h.bp_systolic' if has_col('health_metrics', 'bp_systolic') else 'NULL'
        metric_bp_dia_col = 'h.bp_diastolic' if has_col('health_metrics', 'bp_diastolic') else 'NULL'
        metric_hr_col = 'h.heart_rate' if has_col('health_metrics', 'heart_rate') else 'NULL'
        metric_temp_col = 'h.temperature' if has_col('health_metrics', 'temperature') else 'NULL'
        metric_spo2_col = 'h.spo2' if has_col('health_metrics', 'spo2') else 'NULL'
        metric_rr_col = 'h.respiratory_rate' if has_col('health_metrics', 'respiratory_rate') else 'NULL'
        metric_risk_col = 'h.risk_score' if has_col('health_metrics', 'risk_score') else 'NULL'
        metric_symptom_col = 'h.symptoms' if has_col('health_metrics', 'symptoms') else 'NULL'
        metric_notes_col = 'h.notes' if has_col('health_metrics', 'notes') else 'NULL'
        cur.execute(f'''
            SELECT h.id, h.patient_id, p.name AS patient_name, h.created_at,
                   {metric_bp_sys_col} AS bp_systolic,
                   {metric_bp_dia_col} AS bp_diastolic,
                   {metric_hr_col} AS heart_rate,
                   {metric_temp_col} AS temperature,
                   {metric_spo2_col} AS spo2,
                   {metric_rr_col} AS respiratory_rate,
                   {metric_risk_col} AS risk_score,
                   {metric_symptom_col} AS symptoms,
                   {metric_notes_col} AS notes
            FROM health_metrics h
            LEFT JOIN patients p ON p.id = h.patient_id
            {metric_where}
            ORDER BY h.created_at DESC
            LIMIT 100
        ''', metric_params)
        health_metrics_rows = cur.fetchall()

        diag_params = []
        diag_where = ''
        if q:
            diag_like = f"%{q}%"
            diag_where = 'WHERE (d.name LIKE %s OR d.email LIKE %s OR d.predicted LIKE %s OR d.symptoms LIKE %s)'
            diag_params = [diag_like, diag_like, diag_like, diag_like]
        cur.execute(f'''
            SELECT d.id, d.patient_id, p.name AS patient_name, d.name, d.email,
                   d.symptoms, d.predicted, d.confidence, d.created_at
            FROM diagnoses d
            LEFT JOIN patients p ON p.id = d.patient_id
            {diag_where}
            ORDER BY d.created_at DESC
            LIMIT 100
        ''', diag_params)
        diagnoses = cur.fetchall()

        image_params = []
        image_where = ''
        if q:
            image_like = f"%{q}%"
            image_where = 'WHERE (i.name LIKE %s OR i.email LIKE %s OR i.result LIKE %s OR p.name LIKE %s)'
            image_params = [image_like, image_like, image_like, image_like]
        cur.execute(f'''
            SELECT i.id, i.patient_id, p.name AS patient_name, i.name, i.email,
                   i.image_path, i.result, i.confidence, i.created_at
            FROM image_diagnoses i
            LEFT JOIN patients p ON p.id = i.patient_id
            {image_where}
            ORDER BY i.created_at DESC
            LIMIT 100
        ''', image_params)
        image_diagnoses = cur.fetchall()

        chat_params = []
        chat_where = ''
        if q:
            chat_like = f"%{q}%"
            chat_where = 'WHERE (u.username LIKE %s OR p.name LIKE %s OR c.message LIKE %s)'
            chat_params = [chat_like, chat_like, chat_like]
        cur.execute(f'''
            SELECT c.id, c.user_id, c.patient_id, c.role, c.message, c.provider, c.mode, c.created_at,
                   u.username, p.name AS patient_name
            FROM ai_chat_logs c
            LEFT JOIN users u ON u.id = c.user_id
            LEFT JOIN patients p ON p.id = c.patient_id
            {chat_where}
            ORDER BY c.created_at DESC
            LIMIT 100
        ''', chat_params)
        ai_chat_logs = cur.fetchall()

        audit_logs = []
        if is_admin:
            audit_params = []
            audit_where = ''
            if q:
                audit_like = f"%{q}%"
                audit_where = 'WHERE (u.username LIKE %s OR l.action LIKE %s OR l.details LIKE %s)'
                audit_params = [audit_like, audit_like, audit_like]
            cur.execute(f'''
                SELECT l.id, l.created_at, l.action, l.target_type, l.target_id, l.details,
                       u.username AS actor_username
                FROM admin_audit_logs l
                LEFT JOIN users u ON u.id = l.actor_user_id
                {audit_where}
                ORDER BY l.created_at DESC
                LIMIT 100
            ''', audit_params)
            audit_logs = cur.fetchall()
    except Exception as e:
        app.logger.exception('Failed to build admin_users dashboard: %s', e)
        flash(f'Lỗi tải trang quản trị: {str(e)}', 'error')
        return render_template(
            'admin_users.html',
            is_admin=is_admin,
            active_tab='overview',
            q=q,
            role_filter=role_filter,
            role_counts={'admin': 0, 'receptionist': 0, 'patient': 0},
            users_total=0,
            patient_count=0,
            profile_count=0,
            health_metric_count=0,
            diagnosis_count=0,
            image_diagnosis_count=0,
            ai_chat_count=0,
            audit_count=0,
            avg_risk_score=None,
            high_risk_count=0,
            users=[],
            patients=[],
            health_metrics_rows=[],
            diagnoses=[],
            image_diagnoses=[],
            ai_chat_logs=[],
            audit_logs=[],
        )
    finally:
        conn.close()

    return render_template(
        'admin_users.html',
        is_admin=is_admin,
        active_tab=active_tab,
        q=q,
        role_filter=role_filter,
        role_counts=role_counts,
        users_total=users_total,
        patient_count=patient_count,
        profile_count=profile_count,
        health_metric_count=health_metric_count,
        diagnosis_count=diagnosis_count,
        image_diagnosis_count=image_diagnosis_count,
        ai_chat_count=ai_chat_count,
        audit_count=audit_count,
        avg_risk_score=avg_risk_score,
        high_risk_count=high_risk_count,
        users=users,
        patients=patients,
        health_metrics_rows=health_metrics_rows,
        diagnoses=diagnoses,
        image_diagnoses=image_diagnoses,
        ai_chat_logs=ai_chat_logs,
        audit_logs=audit_logs,
    )


@app.route('/api/auth/change-password', methods=['POST'])
@login_required
def api_auth_change_password():
    data = get_request_data()
    current_password = data.get('current_password') or ''
    new_password = data.get('new_password') or ''
    confirm_password = data.get('confirm_password') or ''

    if new_password != confirm_password:
        return jsonify({'success': False, 'error': 'Mật khẩu xác nhận không khớp.'}), 400

    if len(new_password) < 8:
        return jsonify({'success': False, 'error': 'Mật khẩu mới phải có ít nhất 8 ký tự.'}), 400

    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute('SELECT password FROM users WHERE id = %s', (current_user.id,))
        row = cur.fetchone()
        if not row:
            return jsonify({'success': False, 'error': 'Không tìm thấy tài khoản.'}), 404

        if hash_password(current_password) != row['password']:
            return jsonify({'success': False, 'error': 'Mật khẩu hiện tại không đúng.'}), 400

        cur.execute('''
            UPDATE users
            SET password = %s, force_password_change = 0
            WHERE id = %s
        ''', (hash_password(new_password), current_user.id))
        conn.commit()
        log_admin_action(current_user.id, 'change_password', 'user', current_user.id, 'API password changed')
        return jsonify({'success': True, 'message': 'Đổi mật khẩu thành công!'}), 200
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False, 'error': f'Lỗi khi đổi mật khẩu: {str(e)}'}), 500
    finally:
        conn.close()

@app.route('/diagnose', methods=['GET'])
def public_diagnose():
    """Trang nhập triệu chứng để AI chẩn đoán (công khai)"""
    default_name = ''
    default_email = ''

    if current_user.is_authenticated:
        default_name = current_user.name or current_user.username or ''
        default_email = current_user.email or ''

        if current_user.role == 'patient':
            conn = get_db_connection()
            try:
                cur = conn.cursor()
                cur.execute('SELECT name, email FROM patients WHERE user_id = %s LIMIT 1', (current_user.id,))
                patient = cur.fetchone()
                if patient:
                    if patient.get('name'):
                        default_name = patient.get('name')
                    if patient.get('email'):
                        default_email = patient.get('email')
            finally:
                conn.close()

    return render_template('diagnose.html', default_name=default_name, default_email=default_email)


@app.route('/diagnose/submit', methods=['POST'])
def public_diagnose_submit():
    """Xử lý form chẩn đoán: lưu vào DB và trả kết quả với thông tin chi tiết"""
    name = (request.form.get('name') or request.form.get('patient_name') or '').strip()
    email = (request.form.get('email') or request.form.get('patient_email') or '').strip()
    symptoms_text = request.form.get('symptoms', '').strip()

    symptoms = [s.strip().lower() for s in symptoms_text.split(',') if s.strip()]
    predicted, confidence = ('Không xác định', 0.0)
    diagnosis_details = None

    try:
        service = get_diagnostic_service()
        if not service:
            raise RuntimeError(diagnostic_service_error or 'Dịch vụ chẩn đoán chưa sẵn sàng.')

        service_result = service.predict_disease(symptoms_text)
        if service_result.get('status') != 'success' or not service_result.get('top_predictions'):
            raise ValueError(service_result.get('message') or 'Không nhận được kết quả từ model.')

        top_predictions = service_result.get('top_predictions', [])
        primary_pred = top_predictions[0]

        predicted = primary_pred.get('disease_name', 'Không xác định')
        confidence = float(primary_pred.get('probability', 0.0) or 0.0) / 100.0

        alternatives = []
        for alt in top_predictions[1:]:
            alt_confidence = float(alt.get('probability', 0.0) or 0.0) / 100.0
            alternatives.append({
                'disease': alt.get('disease_name', 'Không xác định'),
                'confidence': alt_confidence,
                'confidence_percent': f"{alt_confidence * 100:.1f}%",
                'severity': 'Cần theo dõi',
                'advice': 'Theo dõi thêm triệu chứng và trao đổi với bác sĩ khi cần.',
                'severity_color': 'warning'
            })

        diagnosis_details = {
            'primary': {
                'disease': predicted,
                'confidence': confidence,
                'confidence_percent': f"{confidence * 100:.1f}%",
                'severity': 'Khả năng cao',
                'advice': 'Kết quả AI chỉ mang tính tham khảo. Vui lòng gặp bác sĩ để được chẩn đoán chính xác.',
                'severity_color': 'info'
            },
            'alternatives': alternatives,
            'symptoms_analyzed': symptoms,
            'model_source': 'keras+label_encoder'
        }
    except Exception as e:
        predicted, confidence = ('Không xác định', 0.0)
        diagnosis_details = {
            'primary': {
                'disease': predicted,
                'confidence': confidence,
                'confidence_percent': '0%',
                'severity': 'Lỗi',
                'advice': f'Không thể chạy model chẩn đoán: {str(e)}',
                'severity_color': 'danger'
            },
            'alternatives': [],
            'symptoms_analyzed': symptoms
        }

    # Lưu kết quả vào DB
    conn = get_db_connection()
    patient_id = None
    try:
        cur = conn.cursor()
        if current_user.is_authenticated and current_user.role == 'patient':
            cur.execute('SELECT id FROM patients WHERE user_id = %s', (current_user.id,))
            patient = cur.fetchone()
            if patient:
                patient_id = patient['id']

        cur.execute('''
            INSERT INTO diagnoses (patient_id, name, email, symptoms, predicted, confidence)
            VALUES (%s, %s, %s, %s, %s, %s)
        ''', (patient_id, name or None, email or None, ','.join(symptoms), predicted, float(confidence)))
        conn.commit()
    except Exception:
        conn.rollback()
    finally:
        conn.close()

    primary = (diagnosis_details or {}).get('primary', {})
    alternatives = (diagnosis_details or {}).get('alternatives', [])
    predictions = []
    if primary:
        predictions.append({
            'disease': primary.get('disease', predicted),
            'confidence': float(primary.get('confidence', confidence) or 0),
            'description': primary.get('advice') or primary.get('severity') or '',
            'recommendations': primary.get('advice') or ''
        })
    for alt in alternatives:
        predictions.append({
            'disease': alt.get('disease', 'Không xác định'),
            'confidence': float(alt.get('confidence', 0) or 0),
            'description': alt.get('advice') or alt.get('severity') or '',
            'recommendations': alt.get('advice') or ''
        })

    if is_api_request():
        return jsonify({
            'success': True,
            'name': name,
            'email': email,
            'symptoms': symptoms_text,
            'predicted': predicted,
            'confidence': confidence,
            'details': diagnosis_details,
        }), 200

    return render_template('diagnosis_result.html', diagnosis={
        'symptoms': symptoms_text,
        'predictions': predictions,
        'created_at': datetime.now().strftime('%d/%m/%Y %H:%M')
    })


# ==================== CHẨN ĐOÁN HÌNH ẢNH (VIÊM PHỔI) ====================
UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'static', 'uploads')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'bmp'}

# Tạo thư mục uploads nếu chưa có
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/diagnose-image', methods=['GET'])
def image_diagnose():
    """Trang chẩn đoán viêm phổi bằng hình ảnh X-quang"""
    from ai_image_diagnosis import get_model_info
    default_name = ''

    if current_user.is_authenticated:
        default_name = current_user.name or current_user.username or ''

        if current_user.role == 'patient':
            conn = get_db_connection()
            try:
                cur = conn.cursor()
                cur.execute('SELECT name FROM patients WHERE user_id = %s', (current_user.id,))
                patient = cur.fetchone()
                if patient and patient.get('name'):
                    default_name = patient.get('name')
            finally:
                conn.close()

    return render_template(
        'diagnose_image.html',
        xray_model_info=get_model_info(),
        default_name=default_name,
    )

@app.route('/diagnose-image/submit', methods=['POST'])
def image_diagnose_submit():
    """Xử lý upload hình ảnh và chẩn đoán viêm phổi"""
    from ai_image_diagnosis import predict_pneumonia, get_model_info

    model_info = get_model_info()
    if app.config.get('XRAY_REQUIRE_TENSORFLOW_MODEL', True):
        if not model_info.get('exists'):
            flash('Chưa tìm thấy file model X-quang (model Xquang/pneumonia_model.keras hoặc .h5).', 'error')
            return redirect(url_for('public_diagnose'))
        if not model_info.get('tensorflow_available'):
            flash('Môi trường hiện tại chưa có TensorFlow nên không thể chạy model X-quang chuẩn. Vui lòng chạy app bằng c:/Test/.venv311/Scripts/python.exe app.py', 'error')
            return redirect(url_for('public_diagnose'))
    
    # Kiểm tra file upload
    if 'xray_image' not in request.files:
        flash('Vui lòng chọn file hình ảnh X-quang.', 'error')
        return redirect(url_for('public_diagnose'))
    
    file = request.files['xray_image']
    
    if file.filename == '':
        flash('Chưa chọn file nào.', 'error')
        return redirect(url_for('public_diagnose'))
    
    if not allowed_file(file.filename):
        flash('Định dạng file không được hỗ trợ. Vui lòng upload file PNG, JPG, JPEG, GIF hoặc BMP.', 'error')
        return redirect(url_for('public_diagnose'))
    
    # Lấy thông tin người dùng (ưu tiên dữ liệu có sẵn trong hồ sơ nếu bỏ trống)
    name = request.form.get('name', '').strip()
    email = ''

    if current_user.is_authenticated:
        email = (current_user.email or '').strip()
        if not name:
            name = (current_user.name or current_user.username or '').strip()

        if current_user.role == 'patient':
            conn = get_db_connection()
            try:
                cur = conn.cursor()
                cur.execute('SELECT name, email FROM patients WHERE user_id = %s', (current_user.id,))
                patient = cur.fetchone()
                if patient:
                    if not name:
                        name = (patient.get('name') or '').strip()
                    email = (patient.get('email') or email).strip()
            finally:
                conn.close()
    
    try:
        # Lưu file với tên unique
        filename = secure_filename(file.filename)
        unique_filename = f"{uuid.uuid4().hex}_{filename}"
        filepath = os.path.join(UPLOAD_FOLDER, unique_filename)
        file.save(filepath)
        
        # Chẩn đoán
        with open(filepath, 'rb') as img_file:
            result = predict_pneumonia(img_file)
        
        if not result['success']:
            flash(f'Lỗi khi chẩn đoán: {result.get("error", "Unknown error")}', 'error')
            return redirect(url_for('public_diagnose'))

        if app.config.get('XRAY_REQUIRE_TENSORFLOW_MODEL', True) and result.get('is_fallback'):
            flash('Hệ thống đang chạy fallback, chưa dùng model X-quang chuẩn. Hãy chuyển sang Python 3.11 (.venv311).', 'error')
            return redirect(url_for('public_diagnose'))
        
        # Lưu kết quả vào database
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute('''
                INSERT INTO image_diagnoses (name, email, image_path, result, confidence, created_at)
                VALUES (%s, %s, %s, %s, %s, %s)
            ''', (name or None, email or None, unique_filename, result['result'], 
                  result['probability'], datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
            conn.commit()
        except Exception as db_error:
            print(f"DB Error: {db_error}")
        finally:
            conn.close()
        
        # Render kết quả
        if is_api_request():
            return jsonify({
                'success': True,
                'name': name,
                'email': email,
                'image_path': f'uploads/{unique_filename}',
                'result': result,
            }), 200

        return render_template(
            'diagnosis_result.html',
            diagnosis={'symptoms': '', 'predictions': []},
            image_result=result,
            uploaded_image=f'uploads/{unique_filename}',
            patient_name=name,
            patient_email=email,
            model_runtime='tensorflow' if not result.get('is_fallback') else 'fallback'
        )
    
    except Exception as e:
        flash(f'Đã xảy ra lỗi: {str(e)}', 'error')
        return redirect(url_for('public_diagnose'))


@app.route('/health', methods=['GET'])
def public_health_tracker():
    """Trang nhập chỉ số sức khỏe / triệu chứng (công khai hoặc bệnh nhân đã đăng nhập)"""
    default_name = ''
    profile = None
    latest_metric = None

    if current_user.is_authenticated and current_user.role == 'patient':
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute('SELECT id, name FROM patients WHERE user_id = %s', (current_user.id,))
            patient = cur.fetchone()
            default_name = (patient.get('name') if patient else None) or current_user.name or current_user.username

            if patient:
                cur.execute('SELECT * FROM health_profiles WHERE patient_id = %s', (patient['id'],))
                profile = cur.fetchone()
                cur.execute('''
                    SELECT * FROM health_metrics
                    WHERE patient_id = %s
                    ORDER BY created_at DESC
                    LIMIT 1
                ''', (patient['id'],))
                latest_metric = cur.fetchone()
        finally:
            conn.close()

    return render_template('health.html', default_name=default_name, profile=profile, latest_metric=latest_metric)


@app.route('/api/health/profile', methods=['GET', 'POST'])
@app.route('/health/profile', methods=['GET', 'POST'])
@login_required
def health_profile():
    """Tạo / cập nhật hồ sơ sức khỏe cá nhân"""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT id FROM patients WHERE user_id = %s', (current_user.id,))
    patient = cur.fetchone()
    if not patient:
        conn.close()
        if is_api_request():
            return jsonify({'error': 'Không tìm thấy hồ sơ bệnh nhân!'}), 404
        flash('Không tìm thấy hồ sơ bệnh nhân!', 'error')
        return redirect(url_for('patient_dashboard'))

    if request.method == 'POST':
        body = get_request_data() if is_api_request() else request.form
        age = body.get('age') or None
        gender = body.get('gender') or None
        height = body.get('height') or None
        weight = body.get('weight') or None
        blood_type = body.get('blood_type') or None
        medical_history = (body.get('medical_history') or '').strip() or None

        cur.execute('SELECT id FROM health_profiles WHERE patient_id = %s', (patient['id'],))
        existing = cur.fetchone()
        if existing:
            cur.execute('''
                UPDATE health_profiles SET age=%s, gender=%s, height=%s, weight=%s, blood_type=%s, medical_history=%s, updated_at=NOW()
                WHERE patient_id=%s
            ''', (age, gender, height, weight, blood_type, medical_history, patient['id']))
        else:
            cur.execute('''
                INSERT INTO health_profiles (patient_id, age, gender, height, weight, blood_type, medical_history)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            ''', (patient['id'], age, gender, height, weight, blood_type, medical_history))
        conn.commit()
        conn.close()
        if is_api_request():
            return jsonify({'success': True, 'message': 'Đã lưu hồ sơ sức khỏe!'}), 200
        flash('Đã lưu hồ sơ sức khỏe!', 'success')
        return redirect(url_for('health_profile'))

    cur.execute('SELECT * FROM health_profiles WHERE patient_id = %s', (patient['id'],))
    profile = cur.fetchone()
    conn.close()
    if is_api_request():
        return jsonify({'success': True, 'profile': profile}), 200
    if is_api_request():
        return jsonify({'success': True, 'profile': serialize_patient_row(profile) if profile else None}), 200

    return render_template('health.html', profile=profile)


@app.route('/api/health/chart-data')
@login_required
def health_chart_data():
    """API trả dữ liệu biểu đồ chỉ số sức khỏe theo thời gian hoặc theo ngày cụ thể."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT id FROM patients WHERE user_id = %s', (current_user.id,))
    patient = cur.fetchone()
    if not patient:
        conn.close()
        return jsonify({'error': 'No patient found'}), 404

    cur.execute('SELECT age, gender, height, weight FROM health_profiles WHERE patient_id = %s', (patient['id'],))
    profile = cur.fetchone() or {}
    thresholds = build_personal_thresholds(
        age=profile.get('age'),
        gender=profile.get('gender'),
        height_cm=profile.get('height'),
        weight_kg=profile.get('weight')
    )

    selected_date = request.args.get('date', type=str)
    days = request.args.get('days', 30, type=int)

    if selected_date:
        # Chế độ xem chi tiết theo một ngày cụ thể
        cur.execute('''
            SELECT heart_rate, bp_systolic, bp_diastolic, temperature, spo2, respiratory_rate, weight, created_at
            FROM health_metrics
            WHERE patient_id = %s AND DATE(created_at) = %s
            ORDER BY created_at ASC
        ''', (patient['id'], selected_date))
        metrics = cur.fetchall()
        mode = 'day'
    else:
        # Chế độ khoảng thời gian: lấy trung bình từng ngày trong khoảng
        cur.execute('''
            SELECT
                DATE(created_at) AS day,
                AVG(heart_rate) AS heart_rate,
                AVG(bp_systolic) AS bp_systolic,
                AVG(bp_diastolic) AS bp_diastolic,
                AVG(temperature) AS temperature,
                AVG(spo2) AS spo2,
                AVG(respiratory_rate) AS respiratory_rate,
                AVG(weight) AS weight
            FROM health_metrics
            WHERE patient_id = %s AND created_at >= DATE_SUB(NOW(), INTERVAL %s DAY)
            GROUP BY DATE(created_at)
            ORDER BY day ASC
        ''', (patient['id'], days))
        metrics = cur.fetchall()
        mode = 'range_avg'

    conn.close()

    def to_num(value, digits=2):
        if value is None:
            return None
        try:
            return round(float(value), digits)
        except (TypeError, ValueError):
            return None

    data = {
        'mode': mode,
        'selected_date': selected_date,
        'thresholds': thresholds,
        'labels': [],
        'heart_rate': [],
        'bp_systolic': [],
        'bp_diastolic': [],
        'temperature': [],
        'spo2': [],
        'respiratory_rate': [],
        'weight': []
    }

    for m in metrics:
        label_value = m.get('created_at') if mode == 'day' else m.get('day')
        data['labels'].append(str(label_value))
        data['heart_rate'].append(to_num(m.get('heart_rate')))
        data['bp_systolic'].append(to_num(m.get('bp_systolic')))
        data['bp_diastolic'].append(to_num(m.get('bp_diastolic')))
        data['temperature'].append(to_num(m.get('temperature')))
        data['spo2'].append(to_num(m.get('spo2')))
        data['respiratory_rate'].append(to_num(m.get('respiratory_rate')))
        data['weight'].append(to_num(m.get('weight')))

    return jsonify(data)


@app.route('/api/health/submit', methods=['POST'])
@app.route('/health/submit', methods=['POST'])
def health_submit():
    """Lưu chỉ số sức khỏe vào DB và đánh giá sơ bộ sức khỏe."""
    data = request.get_json(silent=True) or request.form
    name = data.get('name', '').strip()
    weight = float(data['weight']) if data.get('weight') else None
    height = float(data['height']) if data.get('height') else None
    bp_systolic = int(data['bp_systolic']) if data.get('bp_systolic') else None
    bp_diastolic = int(data['bp_diastolic']) if data.get('bp_diastolic') else None
    heart_rate = int(data['heart_rate']) if data.get('heart_rate') else None
    temperature = float(data['temperature']) if data.get('temperature') else None
    spo2 = float(data['spo2']) if data.get('spo2') else None
    respiratory_rate = int(data['respiratory_rate']) if data.get('respiratory_rate') else None
    symptoms_text = data.get('symptoms', '').strip()
    notes = data.get('notes', '')

    conn = get_db_connection()
    patient_id = None
    patient_email = (current_user.email.strip() if current_user.is_authenticated and current_user.email else None)
    profile_for_threshold = {}
    try:
        cur = conn.cursor()
        if current_user.is_authenticated and current_user.role == 'patient':
            cur.execute('SELECT id, name, email FROM patients WHERE user_id = %s', (current_user.id,))
            patient = cur.fetchone()
            if patient:
                patient_id = patient['id']
                name = patient['name'] or current_user.name or name
                patient_email = patient.get('email')
            else:
                name = current_user.name or name
        else:
            if not name:
                conn.close()
                if is_api_request():
                    return jsonify({'success': False, 'error': 'Vui lòng nhập họ tên trước khi lưu chỉ số!'}), 400
                flash('Vui lòng nhập họ tên trước khi lưu chỉ số!', 'error')
                return redirect(url_for('public_health_tracker'))
            cur.execute(
                'INSERT INTO patients (name, phone, email, created_at) VALUES (%s, %s, %s, NOW())',
                (name, None, None)
            )
            patient_id = cur.lastrowid

        cur.execute('SELECT age, gender, height, weight FROM health_profiles WHERE patient_id = %s', (patient_id,))
        profile_for_threshold = cur.fetchone() or {}

        threshold_height = height if height else profile_for_threshold.get('height')
        threshold_weight = weight if weight else profile_for_threshold.get('weight')
        thresholds = build_personal_thresholds(
            age=profile_for_threshold.get('age'),
            gender=profile_for_threshold.get('gender'),
            height_cm=threshold_height,
            weight_kg=threshold_weight
        )

        bmi_value = None
        if weight and height and height > 0:
            bmi_value = weight / ((height / 100) ** 2)

        risk_score, risk_level = calculate_health_risk_score(
            {
                'heart_rate': heart_rate,
                'bp_systolic': bp_systolic,
                'bp_diastolic': bp_diastolic,
                'temperature': temperature,
                'spo2': spo2,
                'respiratory_rate': respiratory_rate,
                'bmi': bmi_value
            },
            thresholds
        )

        cur.execute('''
            INSERT INTO health_metrics (patient_id, weight, height, bp_systolic, bp_diastolic, heart_rate, temperature, spo2, respiratory_rate, risk_score, symptoms, notes)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ''', (patient_id, weight, height, bp_systolic, bp_diastolic, heart_rate, temperature, spo2, respiratory_rate, risk_score, symptoms_text, notes))
        conn.commit()
        conn.close()

        # --- Đánh giá sơ bộ sức khỏe ---
        assessments = []
        recommendations = []
        has_warning = False
        has_danger = False
        red_flags = []
        alert_flags = []
        hr_thr = thresholds['heart_rate']
        bp_thr = thresholds['bp']
        temp_thr = thresholds['temperature']
        spo2_thr = thresholds['spo2']
        rr_thr = thresholds['respiratory_rate']

        # Heart Rate
        if heart_rate is not None:
            if heart_rate < hr_thr['low_danger'] or heart_rate > hr_thr['high_danger']:
                st, lbl, clr = 'danger', 'Nguy cơ cao', '#e74a3b'
                has_danger = True
                flag_text = f'Nhịp tim nguy hiểm: {heart_rate} bpm'
                red_flags.append(flag_text)
                alert_flags.append(flag_text)
                recommendations.append({'icon': 'fa-heartbeat', 'css_class': 'text-danger', 'title': 'Nhịp tim bất thường nghiêm trọng', 'message': 'Nhịp tim lệch nhiều khỏi ngưỡng cá nhân. Nên kiểm tra lại sau vài phút và liên hệ bác sĩ nếu kéo dài.'})
            elif heart_rate < hr_thr['low_warn']:
                st, lbl, clr = 'warning', 'Thấp', '#f6c23e'
                has_warning = True
                alert_flags.append(f'Nhịp tim thấp: {heart_rate} bpm')
                recommendations.append({'icon': 'fa-heartbeat', 'css_class': 'text-warning', 'title': 'Nhịp tim thấp', 'message': 'Nhịp tim của bạn dưới mức bình thường. Nếu bạn không phải vận động viên, hãy tham khảo ý kiến bác sĩ.'})
            elif heart_rate > hr_thr['high_warn']:
                st, lbl, clr = 'danger', 'Cao', '#e74a3b'
                has_danger = True
                alert_flags.append(f'Nhịp tim cao: {heart_rate} bpm')
                recommendations.append({'icon': 'fa-heartbeat', 'css_class': 'text-danger', 'title': 'Nhịp tim cao', 'message': 'Nhịp tim vượt mức bình thường. Hãy nghỉ ngơi, thư giãn và theo dõi tiếp. Nếu kéo dài, hãy gặp bác sĩ.'})
            else:
                st, lbl, clr = 'good', 'Bình thường', '#1cc88a'
            assessments.append({'label': 'Nhịp tim', 'value': f'{heart_rate} bpm', 'icon': 'fas fa-heartbeat', 'color': clr, 'status_label': lbl, 'normal_range': f"Ngưỡng cá nhân: {hr_thr['low_warn']}-{hr_thr['high_warn']} bpm"})

        # Blood Pressure
        if bp_systolic is not None and bp_diastolic is not None:
            if bp_systolic >= bp_thr['sys_high_danger'] or bp_diastolic >= bp_thr['dia_high_danger']:
                st, lbl, clr = 'danger', 'Cao', '#e74a3b'
                has_danger = True
                flag_text = f'Huyết áp cao nguy hiểm: {bp_systolic}/{bp_diastolic} mmHg'
                red_flags.append(flag_text)
                alert_flags.append(flag_text)
                recommendations.append({'icon': 'fa-tachometer-alt', 'css_class': 'text-danger', 'title': 'Huyết áp cao', 'message': 'Huyết áp ở mức cao. Hạn chế muối, tập thể dục đều đặn và tham khảo ý kiến bác sĩ ngay.'})
            elif bp_systolic >= bp_thr['sys_high_warn'] or bp_diastolic >= bp_thr['dia_high_warn']:
                st, lbl, clr = 'warning', 'Hơi cao', '#f6c23e'
                has_warning = True
                alert_flags.append(f'Huyết áp hơi cao: {bp_systolic}/{bp_diastolic} mmHg')
                recommendations.append({'icon': 'fa-tachometer-alt', 'css_class': 'text-warning', 'title': 'Huyết áp hơi cao', 'message': 'Huyết áp hơi cao hơn bình thường. Nên giảm muối, tăng rau xanh và tập thể dục.'})
            elif bp_systolic < bp_thr['sys_low_warn'] or bp_diastolic < bp_thr['dia_low_warn']:
                st, lbl, clr = 'warning', 'Thấp', '#f6c23e'
                has_warning = True
                alert_flags.append(f'Huyết áp thấp: {bp_systolic}/{bp_diastolic} mmHg')
                recommendations.append({'icon': 'fa-tachometer-alt', 'css_class': 'text-warning', 'title': 'Huyết áp thấp', 'message': 'Huyết áp dưới ngưỡng bình thường. Uống đủ nước, ăn đủ chất. Nếu chóng mặt, hãy gặp bác sĩ.'})
            else:
                st, lbl, clr = 'good', 'Bình thường', '#1cc88a'
            assessments.append({'label': 'Huyết áp', 'value': f'{bp_systolic}/{bp_diastolic} mmHg', 'icon': 'fas fa-tachometer-alt', 'color': clr, 'status_label': lbl, 'normal_range': f"Ngưỡng cá nhân: {bp_thr['sys_low_warn']}-{bp_thr['sys_high_warn']}/{bp_thr['dia_low_warn']}-{bp_thr['dia_high_warn']} mmHg"})

        # Temperature
        if temperature is not None:
            if temperature > temp_thr['high_danger']:
                st, lbl, clr = 'danger', 'Sốt cao', '#e74a3b'
                has_danger = True
                flag_text = f'Sốt cao: {temperature}°C'
                red_flags.append(flag_text)
                alert_flags.append(flag_text)
                recommendations.append({'icon': 'fa-thermometer-full', 'css_class': 'text-danger', 'title': 'Sốt cao', 'message': 'Nhiệt độ cơ thể cao. Hãy nghỉ ngơi, uống nhiều nước, dùng thuốc hạ sốt và gặp bác sĩ nếu kéo dài.'})
            elif temperature > temp_thr['high_warn']:
                st, lbl, clr = 'warning', 'Sốt nhẹ', '#f6c23e'
                has_warning = True
                alert_flags.append(f'Sốt nhẹ: {temperature}°C')
                recommendations.append({'icon': 'fa-thermometer-half', 'css_class': 'text-warning', 'title': 'Sốt nhẹ', 'message': 'Nhiệt độ hơi cao. Theo dõi tiếp, uống đủ nước và nghỉ ngơi.'})
            elif temperature < temp_thr['low_warn']:
                st, lbl, clr = 'warning', 'Thấp', '#f6c23e'
                has_warning = True
                alert_flags.append(f'Nhiệt độ thấp: {temperature}°C')
            else:
                st, lbl, clr = 'good', 'Bình thường', '#1cc88a'
            assessments.append({'label': 'Nhiệt độ', 'value': f'{temperature}°C', 'icon': 'fas fa-thermometer-half', 'color': clr, 'status_label': lbl, 'normal_range': f"Ngưỡng cá nhân: {temp_thr['low_warn']:.1f}-{temp_thr['high_warn']:.1f}°C"})

        # SpO2
        if spo2 is not None:
            if spo2 < spo2_thr['low_danger']:
                st, lbl, clr = 'danger', 'Nguy hiểm', '#e74a3b'
                has_danger = True
                flag_text = f'SpO2 rất thấp: {spo2}%'
                red_flags.append(flag_text)
                alert_flags.append(flag_text)
                recommendations.append({'icon': 'fa-lungs', 'css_class': 'text-danger', 'title': 'SpO2 rất thấp', 'message': 'Nồng độ oxy trong máu ở mức nguy hiểm. Cần đến cơ sở y tế NGAY LẬP TỨC.'})
            elif spo2 < spo2_thr['low_warn']:
                st, lbl, clr = 'warning', 'Thấp', '#f6c23e'
                has_warning = True
                alert_flags.append(f'SpO2 thấp: {spo2}%')
                recommendations.append({'icon': 'fa-lungs', 'css_class': 'text-warning', 'title': 'SpO2 thấp', 'message': 'Oxy trong máu thấp hơn mức lý tưởng. Hít thở sâu, thoáng khí. Nếu khó thở, gặp bác sĩ.'})
            else:
                st, lbl, clr = 'good', 'Bình thường', '#1cc88a'
            assessments.append({'label': 'SpO2', 'value': f'{spo2}%', 'icon': 'fas fa-lungs', 'color': clr, 'status_label': lbl, 'normal_range': f"Ngưỡng cá nhân: >= {spo2_thr['low_warn']}%"})

        # Respiratory Rate
        if respiratory_rate is not None:
            if respiratory_rate < rr_thr['low_warn']:
                st, lbl, clr = 'warning', 'Thấp', '#f6c23e'
                has_warning = True
                alert_flags.append(f'Nhịp thở thấp: {respiratory_rate} lần/phút')
            elif respiratory_rate > rr_thr['high_warn']:
                st, lbl, clr = 'warning', 'Cao', '#f6c23e'
                has_warning = True
                alert_flags.append(f'Nhịp thở cao: {respiratory_rate} lần/phút')
                recommendations.append({'icon': 'fa-wind', 'css_class': 'text-warning', 'title': 'Nhịp thở nhanh', 'message': 'Nhịp thở nhanh hơn bình thường. Hãy thư giãn và hít thở sâu. Nếu kéo dài, hãy gặp bác sĩ.'})
            else:
                st, lbl, clr = 'good', 'Bình thường', '#1cc88a'
            assessments.append({'label': 'Nhịp thở', 'value': f'{respiratory_rate} lần/phút', 'icon': 'fas fa-wind', 'color': clr, 'status_label': lbl, 'normal_range': f"Ngưỡng cá nhân: {rr_thr['low_warn']}-{rr_thr['high_warn']} lần/phút"})

        # BMI
        if weight and height and height > 0:
            bmi = weight / ((height / 100) ** 2)
            if bmi < 18.5:
                st, lbl, clr = 'warning', 'Thiếu cân', '#f6c23e'
                has_warning = True
                alert_flags.append(f'BMI thiếu cân: {bmi:.1f}')
                recommendations.append({'icon': 'fa-weight', 'css_class': 'text-warning', 'title': 'Thiếu cân', 'message': 'Chỉ số BMI cho thấy bạn thiếu cân. Hãy bổ sung dinh dưỡng đầy đủ.'})
            elif bmi < 25:
                st, lbl, clr = 'good', 'Bình thường', '#1cc88a'
            elif bmi < 30:
                st, lbl, clr = 'warning', 'Thừa cân', '#f6c23e'
                has_warning = True
                alert_flags.append(f'BMI thừa cân: {bmi:.1f}')
                recommendations.append({'icon': 'fa-weight', 'css_class': 'text-warning', 'title': 'Thừa cân', 'message': 'BMI hơi cao. Nên tăng cường vận động và kiểm soát chế độ ăn uống.'})
            else:
                st, lbl, clr = 'danger', 'Béo phì', '#e74a3b'
                has_danger = True
                flag_text = f'BMI béo phì: {bmi:.1f}'
                red_flags.append(flag_text)
                alert_flags.append(flag_text)
                recommendations.append({'icon': 'fa-weight', 'css_class': 'text-danger', 'title': 'Béo phì', 'message': 'BMI ở mức béo phì. Cần có kế hoạch giảm cân với sự tư vấn của bác sĩ.'})
            assessments.append({'label': 'BMI', 'value': f'{bmi:.1f}', 'icon': 'fas fa-weight', 'color': clr, 'status_label': lbl, 'normal_range': 'Bình thường: 18.5-24.9'})

        risk_color = '#1cc88a' if risk_level == 'good' else ('#f6c23e' if risk_level == 'warning' else '#e74a3b')
        risk_label = 'Nguy cơ thấp' if risk_level == 'good' else ('Nguy cơ trung bình' if risk_level == 'warning' else 'Nguy cơ cao')
        assessments.insert(0, {
            'label': 'Health Risk Score',
            'value': f'{risk_score}/100',
            'icon': 'fas fa-shield-heart',
            'color': risk_color,
            'status_label': risk_label,
            'normal_range': 'Điểm tổng hợp từ các chỉ số hiện tại'
        })

        # Overall status
        if has_danger:
            overall_status = 'danger'
            overall_label = 'Cần chú ý ngay!'
            overall_message = 'Một số chỉ số sức khỏe ở mức cần quan tâm. Hãy xem khuyến nghị bên dưới và cân nhắc đến gặp bác sĩ.'
        elif has_warning:
            overall_status = 'warning'
            overall_label = 'Sức khỏe ổn, cần theo dõi thêm'
            overall_message = 'Một vài chỉ số hơi lệch khỏi mức bình thường. Hãy tiếp tục theo dõi và điều chỉnh lối sống.'
        else:
            overall_status = 'good'
            overall_label = 'Sức khỏe tốt!'
            overall_message = 'Các chỉ số sức khỏe của bạn đều trong ngưỡng bình thường. Hãy duy trì lối sống lành mạnh!'

        if not assessments:
            overall_status = 'warning'
            overall_label = 'Chưa đủ dữ liệu'
            overall_message = 'Bạn chưa nhập đủ chỉ số để đánh giá. Hãy nhập thêm thông tin sức khỏe.'

        email_alert = {'sent': False, 'level': None, 'message': None}
        has_exceeded_metrics = has_warning or has_danger
        if has_exceeded_metrics:
            alert_level = 'danger' if has_danger else 'warning'
            email_flags = alert_flags if alert_flags else red_flags
            if patient_email:
                sent = send_health_alert_email(
                    patient_email,
                    name or 'Người dùng',
                    risk_score,
                    email_flags,
                    alert_level=alert_level,
                )
                if sent:
                    email_alert = {
                        'sent': True,
                        'level': alert_level,
                        'message': f'Đã gửi email cảnh báo sức khỏe tới {patient_email}.'
                    }
                    flash(email_alert['message'], 'warning')
                else:
                    email_alert = {
                        'sent': False,
                        'level': alert_level,
                        'message': 'Phát hiện chỉ số vượt ngưỡng nhưng chưa gửi được email cảnh báo. Vui lòng kiểm tra cấu hình email hệ thống.'
                    }
                    flash(email_alert['message'], 'warning')
            else:
                email_alert = {
                    'sent': False,
                    'level': alert_level,
                    'message': 'Phát hiện chỉ số vượt ngưỡng nhưng tài khoản chưa có email nhận cảnh báo. Vui lòng cập nhật email trong hồ sơ.'
                }
                flash(email_alert['message'], 'warning')

        # AI diagnosis if symptoms
        ai_diagnosis = None
        if symptoms_text:
            symptoms_list = [s.strip().lower() for s in symptoms_text.split(',') if s.strip()]
            try:
                service = get_diagnostic_service()
                if not service:
                    raise RuntimeError(diagnostic_service_error or 'Dịch vụ chẩn đoán chưa sẵn sàng.')

                service_result = service.predict_disease(symptoms_text)
                if service_result.get('status') != 'success' or not service_result.get('top_predictions'):
                    raise ValueError(service_result.get('message') or 'Không nhận được kết quả từ model.')

                primary_pred = service_result['top_predictions'][0]
                predicted = primary_pred.get('disease_name', 'Không xác định')
                confidence = float(primary_pred.get('probability', 0.0) or 0.0) / 100.0
                ai_diagnosis = {'predicted': predicted, 'confidence': confidence, 'symptoms': symptoms_list}
            except Exception as exc:
                ai_diagnosis = {
                    'predicted': 'Không xác định',
                    'confidence': 0.0,
                    'symptoms': symptoms_list,
                    'error': str(exc)
                }

        from datetime import datetime
        timestamp = datetime.now().strftime('%d/%m/%Y %H:%M')

        response_payload = {
            'success': True,
            'message': 'Đã lưu chỉ số sức khỏe thành công!',
            'name': name,
            'risk_score': risk_score,
            'risk_level': risk_level,
            'overall_status': overall_status,
            'overall_label': overall_label,
            'overall_message': overall_message,
            'assessments': assessments,
            'recommendations': recommendations,
            'email_alert': email_alert,
            'ai_diagnosis': ai_diagnosis,
            'timestamp': timestamp,
            'threshold_meta': thresholds.get('meta', {}),
            'threshold_body_form': body_form_label(thresholds.get('meta', {}).get('body_form')),
        }

        if is_api_request():
            return jsonify(response_payload), 200

        return render_template(
            'health_result.html',
            result=response_payload,
            patient_name=name,
            entered_values={
                'heart_rate': heart_rate,
                'bp_systolic': bp_systolic,
                'bp_diastolic': bp_diastolic,
                'temperature': temperature,
                'spo2': spo2,
                'respiratory_rate': respiratory_rate,
                'bmi': round((weight / ((height / 100) ** 2)), 1) if weight and height and height > 0 else None,
            }
        )

    except Exception as e:
        conn.rollback()
        conn.close()
        if is_api_request():
            return jsonify({'success': False, 'error': f'Lỗi khi lưu chỉ số: {str(e)}'}), 500
        flash(f'Lỗi khi lưu chỉ số: {str(e)}', 'error')
        return redirect(url_for('public_health_tracker'))


@app.route('/api/health/history')
@app.route('/health/history')
@patient_required
def patient_health_history():
    """Hiển thị lịch sử các chỉ số sức khỏe cho bệnh nhân đang đăng nhập"""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT id FROM patients WHERE user_id = %s', (current_user.id,))
    patient = cur.fetchone()
    if not patient:
        conn.close()
        flash('Không tìm thấy hồ sơ bệnh nhân!', 'error')
        return redirect(url_for('patient_dashboard'))

    cur.execute('SELECT age, gender, height, weight FROM health_profiles WHERE patient_id = %s', (patient['id'],))
    profile = cur.fetchone() or {}
    thresholds = build_personal_thresholds(
        age=profile.get('age'),
        gender=profile.get('gender'),
        height_cm=profile.get('height'),
        weight_kg=profile.get('weight')
    )

    cur.execute('SELECT * FROM health_metrics WHERE patient_id = %s ORDER BY created_at DESC', (patient['id'],))
    metrics = cur.fetchall()
    conn.close()

    if is_api_request():
        return jsonify({
            'profile': profile,
            'thresholds': thresholds,
            'metrics': metrics,
            'body_form_text': body_form_label(thresholds.get('meta', {}).get('body_form'))
        })

    return render_template(
        'health_history.html',
        profile=profile,
        thresholds=thresholds,
        metrics=metrics,
        body_form_text=body_form_label(thresholds.get('meta', {}).get('body_form'))
    )


@app.route('/links')
@admin_required
def links():
    """Trang tổng hợp liên kết chức năng, hiển thị theo vai trò/ngữ cảnh"""
    return redirect('/')


@app.route('/api/diagnosis/symptom', methods=['POST'])
@app.route('/api/diagnose', methods=['POST'])
def api_diagnose():
    """Endpoint JSON cho chẩn đoán: nhận {"symptoms": "sốt, ho"} hoặc ["sốt","ho"]
    Trả về JSON: {label: ..., confidence: ...}
    """
    body = request.get_json(force=True)
    if not body:
        return jsonify({'error': 'Missing JSON body'}), 400

    symptoms = body.get('symptoms')
    if isinstance(symptoms, str):
        symptoms_list = [s.strip().lower() for s in symptoms.split(',') if s.strip()]
    elif isinstance(symptoms, list):
        symptoms_list = [str(s).strip().lower() for s in symptoms if str(s).strip()]
    else:
        return jsonify({'error': 'symptoms must be string or list'}), 400

    try:
        service = get_diagnostic_service()
        if not service:
            return jsonify({'error': diagnostic_service_error or 'Dịch vụ chẩn đoán chưa sẵn sàng.'}), 503

        normalized_text = ', '.join(symptoms_list)
        service_result = service.predict_disease(normalized_text)
        if service_result.get('status') != 'success' or not service_result.get('top_predictions'):
            return jsonify({'error': service_result.get('message') or 'Không nhận được kết quả từ model.'}), 503

        top_predictions = service_result['top_predictions']
        primary_pred = top_predictions[0]
        label = primary_pred.get('disease_name', 'Không xác định')
        conf = float(primary_pred.get('probability', 0.0) or 0.0) / 100.0

        return jsonify({
            'label': label,
            'confidence': conf,
            'status': service_result.get('status'),
            'input_symptoms': service_result.get('input_symptoms'),
            'top_predictions': top_predictions,
            'model_source': 'keras+label_encoder'
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/ai/chat', methods=['POST'])
def api_ai_chat():
    """Chat assistant endpoint backed by Grok API."""
    body = request.get_json(silent=True) or {}
    message = (body.get('message') or '').strip()
    if not message:
        return jsonify({'error': 'Thiếu nội dung câu hỏi.'}), 400

    if len(message) > 1600:
        message = message[:1600]

    context_text = build_user_health_context_for_chat()
    provider = resolve_ai_provider()
    actor_user_id = current_user.id if current_user.is_authenticated else None

    save_ai_chat_message(actor_user_id, 'user', message, provider=provider, mode='request')

    try:
        if provider == 'grok':
            reply = call_grok_chat_completion(message, context_text)
        elif provider == 'groq':
            reply = call_groq_chat_completion(message, context_text)
        else:
            return jsonify({'error': f'Provider {provider} chưa được hỗ trợ. Dùng grok hoặc groq.'}), 400

        if not reply:
            reply = 'Mình chưa có đủ dữ liệu để trả lời rõ ràng. Bạn thử mô tả cụ thể hơn nhé.'
        save_ai_chat_message(actor_user_id, 'assistant', reply, provider=provider, mode='live')
        return jsonify({'reply': reply, 'provider': provider, 'mode': 'live'})
    except Exception as e:
        fallback = (
            'Trợ lý AI đang bận hoặc chưa kết nối được dịch vụ. '
            'Bạn vui lòng thử lại sau vài giây. Nếu có triệu chứng nặng, hãy liên hệ cơ sở y tế ngay.'
        )
        print(f'AI chat error: {str(e)}')
        save_ai_chat_message(actor_user_id, 'assistant', fallback, provider=provider, mode='fallback')
        return jsonify({'reply': fallback, 'provider': provider, 'mode': 'fallback'}), 200


@app.route('/api/ai/chat/history', methods=['GET'])
def api_ai_chat_history():
    """Return recent AI chat history for current user."""
    if not current_user.is_authenticated:
        return jsonify({'messages': []})

    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('''
            SELECT role, message, provider, mode, created_at
            FROM ai_chat_logs
            WHERE user_id = %s
            ORDER BY created_at DESC
            LIMIT 20
        ''', (current_user.id,))
        rows = cur.fetchall()
        rows.reverse()
        return jsonify({'messages': rows})
    except Exception:
        return jsonify({'messages': []})
    finally:
        if conn:
            conn.close()


@app.route('/api/diagnosis/image', methods=['POST'])
def api_image_diagnose():
    """JSON API for X-ray diagnosis while keeping the HTML upload page intact."""
    from ai_image_diagnosis import predict_pneumonia, check_model_exists

    if not check_model_exists():
        return jsonify({'error': 'Model chẩn đoán chưa được cài đặt.'}), 503

    if 'xray_image' not in request.files:
        return jsonify({'error': 'Vui lòng upload file xray_image.'}), 400

    file = request.files['xray_image']
    if file.filename == '':
        return jsonify({'error': 'Chưa chọn file nào.'}), 400

    if not allowed_file(file.filename):
        return jsonify({'error': 'Định dạng file không được hỗ trợ.'}), 400

    name = request.form.get('name', '').strip()
    email = request.form.get('email', '').strip()

    try:
        filename = secure_filename(file.filename)
        unique_filename = f"{uuid.uuid4().hex}_{filename}"
        filepath = os.path.join(UPLOAD_FOLDER, unique_filename)
        file.save(filepath)

        with open(filepath, 'rb') as img_file:
            result = predict_pneumonia(img_file)

        if not result.get('success'):
            return jsonify({'error': result.get('error', 'Unknown error')}), 500

        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute('''
                INSERT INTO image_diagnoses (name, email, image_path, result, confidence, created_at)
                VALUES (%s, %s, %s, %s, %s, %s)
            ''', (name or None, email or None, unique_filename, result['result'], result['probability'], datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
            conn.commit()
        finally:
            conn.close()

        return jsonify({
            'success': True,
            'image_path': f'uploads/{unique_filename}',
            'result': result,
            'submitted_by': {'name': name or None, 'email': email or None}
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ==================== ROUTES SAU ĐĂNG NHẬP ====================

@app.route('/home')
@login_required
def home():
    """Trang chủ sau khi đăng nhập - phân theo role"""
    if current_user.role == 'patient':
        return redirect('/patient/dashboard')
    if current_user.role in ['admin', 'receptionist']:
        return redirect('/admin/users?tab=overview')
    return redirect('/')

@app.route('/patient/dashboard')
@patient_required
def patient_dashboard():
    """Dashboard dành cho bệnh nhân"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute('''
            SELECT p.*, u.username, u.email AS user_email, u.phone AS user_phone
            FROM patients p
            LEFT JOIN users u ON u.id = p.user_id
            WHERE p.user_id = %s
            LIMIT 1
        ''', (current_user.id,))
        patient = cur.fetchone()

        if not patient:
            cur.execute('SELECT username, name, email, phone FROM users WHERE id = %s', (current_user.id,))
            user_row = cur.fetchone() or {}
            patient = {
                'id': None,
                'name': user_row.get('name') or current_user.name or current_user.username,
                'email': user_row.get('email') or current_user.email,
                'phone': user_row.get('phone'),
                'address': None,
                'date_of_birth': None,
                'gender': None,
                'created_at': None,
                'username': user_row.get('username') or current_user.username,
                'user_email': user_row.get('email') or current_user.email,
                'user_phone': user_row.get('phone'),
            }

        profile = None
        metrics = []
        latest_metric = None
        latest_diagnosis = None
        latest_image_diagnosis = None

        if patient.get('id'):
            cur.execute('SELECT * FROM health_profiles WHERE patient_id = %s LIMIT 1', (patient['id'],))
            profile = cur.fetchone()

            cur.execute('''
                SELECT id, created_at, weight, height, bp_systolic, bp_diastolic,
                       heart_rate, temperature, spo2, respiratory_rate, symptoms, notes, risk_score
                FROM health_metrics
                WHERE patient_id = %s
                ORDER BY created_at DESC
                LIMIT 15
            ''', (patient['id'],))
            metrics = cur.fetchall()
            latest_metric = metrics[0] if metrics else None

            cur.execute('''
                SELECT predicted, confidence, created_at
                FROM diagnoses
                WHERE patient_id = %s
                ORDER BY created_at DESC
                LIMIT 1
            ''', (patient['id'],))
            latest_diagnosis = cur.fetchone()

            cur.execute('''
                SELECT result, confidence, created_at
                FROM image_diagnoses
                WHERE patient_id = %s
                ORDER BY created_at DESC
                LIMIT 1
            ''', (patient['id'],))
            latest_image_diagnosis = cur.fetchone()

        def choose_value(*vals):
            for v in vals:
                if v is not None and v != '':
                    return v
            return None

        display_name = choose_value(patient.get('name'), current_user.name, current_user.username)
        display_email = choose_value(patient.get('email'), patient.get('user_email'), current_user.email)
        display_phone = choose_value(patient.get('phone'), patient.get('user_phone'))

        latest_weight = choose_value(
            latest_metric.get('weight') if latest_metric else None,
            profile.get('weight') if profile else None,
        )
        latest_height = choose_value(
            latest_metric.get('height') if latest_metric else None,
            profile.get('height') if profile else None,
        )

        bmi_value = None
        try:
            if latest_weight and latest_height:
                h = float(latest_height)
                if h > 10:
                    h = h / 100.0
                if h > 0:
                    bmi_value = round(float(latest_weight) / (h * h), 1)
        except Exception:
            bmi_value = None

        recommendations = []
        if latest_metric:
            hr = latest_metric.get('heart_rate')
            temp = latest_metric.get('temperature')
            spo2 = latest_metric.get('spo2')
            bp_sys = latest_metric.get('bp_systolic')
            risk = latest_metric.get('risk_score')

            if spo2 is not None and float(spo2) < 95:
                recommendations.append('SpO2 thấp, nên theo dõi hô hấp và đến cơ sở y tế nếu khó thở.')
            if temp is not None and float(temp) >= 38:
                recommendations.append('Nhiệt độ cao, nên nghỉ ngơi, bổ sung nước và theo dõi sốt.')
            if hr is not None and (int(hr) > 110 or int(hr) < 50):
                recommendations.append('Nhịp tim bất thường, cần theo dõi thêm trong ngày hôm nay.')
            if bp_sys is not None and int(bp_sys) >= 140:
                recommendations.append('Huyết áp tâm thu cao, nên giảm muối và kiểm tra lại huyết áp.')
            if risk is not None and int(risk) < 60:
                recommendations.append('Điểm rủi ro thấp, nên ưu tiên khám sớm để được tư vấn trực tiếp.')

        if not recommendations:
            recommendations.append('Giữ lối sống cân bằng: ngủ đủ, vận động nhẹ, uống đủ nước mỗi ngày.')
            recommendations.append('Duy trì theo dõi chỉ số định kỳ để phát hiện thay đổi sớm.')

        return render_template(
            'dashboard.html',
            patient=patient,
            profile=profile,
            metrics=metrics,
            latest_metric=latest_metric,
            latest_diagnosis=latest_diagnosis,
            latest_image_diagnosis=latest_image_diagnosis,
            display_name=display_name,
            display_email=display_email,
            display_phone=display_phone,
            bmi_value=bmi_value,
            recommendations=recommendations,
        )
    finally:
        conn.close()

@app.route('/patient/update_info', methods=['POST'])
@patient_required
def patient_update_info():
    """Bệnh nhân cập nhật thông tin cá nhân"""
    data = get_request_data()
    conn = get_db_connection()
    
    try:
        cur = conn.cursor()
        name = (data.get('name') or '').strip() or None
        phone = (data.get('phone') or '').strip() or None
        email = (data.get('email') or '').strip() or None
        address = (data.get('address') or '').strip() or None
        date_of_birth = (data.get('date_of_birth') or '').strip() or None
        gender = (data.get('gender') or '').strip() or None

        cur.execute('SELECT id FROM patients WHERE user_id = %s LIMIT 1', (current_user.id,))
        patient_row = cur.fetchone()

        # Cập nhật thông tin bệnh nhân
        if patient_row:
            cur.execute('''
                UPDATE patients 
                SET name = %s, phone = %s, email = %s, address = %s, date_of_birth = %s, gender = %s
                WHERE user_id = %s
            ''', (name, phone, email, address, date_of_birth, gender, current_user.id))
        else:
            cur.execute('''
                INSERT INTO patients (name, phone, email, address, date_of_birth, gender, user_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            ''', (name, phone, email, address, date_of_birth, gender, current_user.id))
        
        # Cập nhật thông tin user
        cur.execute('''
            UPDATE users 
            SET name = %s, phone = %s, email = %s
            WHERE id = %s
        ''', (name, phone, email, current_user.id))

        current_user.name = name
        current_user.email = email
        current_user.phone = phone
        current_user.address = address
        current_user.date_of_birth = date_of_birth
        current_user.gender = gender
        
        conn.commit()
        conn.close()
        
        return jsonify({'success': True, 'message': 'Cập nhật thông tin thành công!'})
        
    except Exception as e:
        conn.close()
        return jsonify({'success': False, 'message': f'Lỗi: {str(e)}'})

# ==================== ROUTES QUẢN LÝ (STAFF) ====================

@app.route('/patients')
@staff_required
def patients():
    """Quản lý người dùng - chỉ staff"""
    return redirect(url_for('admin_users', tab='patients'))


@app.route('/admin/health_metrics')
@staff_required
def admin_health_metrics():
    """Admin/staff view to list all health metrics"""
    q = request.args.get('q', '').strip()
    sort = request.args.get('sort', 'created_at')
    order = request.args.get('order', 'desc').lower()
    page = max(1, request.args.get('page', 1, type=int))
    per_page = min(100, max(10, request.args.get('per_page', 20, type=int)))

    sort_map = {
        'created_at': 'h.created_at',
        'patient_name': 'p.name',
        'temperature': 'h.temperature',
        'heart_rate': 'h.heart_rate',
        'spo2': 'h.spo2'
    }
    sort_col = sort_map.get(sort, 'h.created_at')
    order_sql = 'ASC' if order == 'asc' else 'DESC'
    offset = (page - 1) * per_page

    conn = get_db_connection()
    cur = conn.cursor()
    where_clause = ''
    params = []
    if q:
        where_clause = 'WHERE (p.name LIKE %s OR h.symptoms LIKE %s)'
        like_q = f"%{q}%"
        params.extend([like_q, like_q])

    cur.execute(f'''
        SELECT COUNT(*) AS cnt
        FROM health_metrics h
        LEFT JOIN patients p ON h.patient_id = p.id
        {where_clause}
    ''', params)
    total = cur.fetchone()['cnt']

    cur.execute(f'''
        SELECT h.*, p.name as patient_name
        FROM health_metrics h
        LEFT JOIN patients p ON h.patient_id = p.id
        {where_clause}
        ORDER BY {sort_col} {order_sql}
        LIMIT %s OFFSET %s
    ''', params + [per_page, offset])
    metrics = cur.fetchall()
    conn.close()
    total_pages = (total + per_page - 1) // per_page
    return redirect(url_for('admin_users', tab='metrics', q=q))


@app.route('/admin/health_metrics/export')
@staff_required
def admin_health_metrics_export():
    """Export health metrics as CSV with current filters."""
    q = request.args.get('q', '').strip()

    conn = get_db_connection()
    cur = conn.cursor()
    params = []
    where_clause = ''
    if q:
        where_clause = 'WHERE (p.name LIKE %s OR h.symptoms LIKE %s)'
        like_q = f"%{q}%"
        params.extend([like_q, like_q])

    cur.execute(f'''
        SELECT h.id, p.name AS patient_name, h.created_at, h.weight, h.temperature,
               h.bp_systolic, h.bp_diastolic, h.heart_rate, h.spo2, h.respiratory_rate, h.symptoms
        FROM health_metrics h
        LEFT JOIN patients p ON h.patient_id = p.id
        {where_clause}
        ORDER BY h.created_at DESC
    ''', params)
    rows = cur.fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['id', 'patient_name', 'created_at', 'weight', 'temperature', 'bp_systolic', 'bp_diastolic', 'heart_rate', 'spo2', 'respiratory_rate', 'symptoms'])
    for r in rows:
        writer.writerow([
            r['id'], r['patient_name'], r['created_at'], r['weight'], r['temperature'],
            r['bp_systolic'], r['bp_diastolic'], r['heart_rate'], r['spo2'], r['respiratory_rate'], r['symptoms']
        ])

    log_admin_action(current_user.id, 'export_health_metrics_csv', 'health_metrics', None, f'filters q={q}')
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename=health_metrics_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv'}
    )

@app.route('/add_patient', methods=['POST'])
@staff_required
def add_patient():
    """Thêm người dùng - chỉ staff"""
    data = request.get_json()
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute('''
            INSERT INTO patients (name, phone, email, address, date_of_birth, gender)
            VALUES (%s, %s, %s, %s, %s, %s)
        ''', (data['name'], data['phone'], data['email'], data['address'], data['dob'], data['gender']))
        new_id = cur.lastrowid
        conn.commit()
        if current_user.is_authenticated and current_user.role in ['admin', 'receptionist']:
            log_admin_action(current_user.id, 'add_patient', 'patient', new_id, data.get('name'))
        conn.close()
        return jsonify({'success': True, 'message': 'Thêm người dùng thành công!'})
    except Exception as e:
        conn.close()
        return jsonify({'success': False, 'message': f'Lỗi: {str(e)}'})

@app.route('/delete_patient/<int:patient_id>')
@staff_required
def delete_patient(patient_id):
    """Xóa người dùng - chỉ staff"""
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        # Không còn lịch hẹn; kiểm tra ràng buộc health_metrics
        cur.execute('SELECT COUNT(*) as cnt FROM health_metrics WHERE patient_id = %s', (patient_id,))
        metrics = cur.fetchone()['cnt']
        if metrics > 0:
            conn.close()
            return jsonify({'success': False, 'message': 'Không thể xóa người dùng đã có dữ liệu sức khỏe!'})
        
        cur.execute('DELETE FROM patients WHERE id = %s', (patient_id,))
        conn.commit()
        if current_user.is_authenticated and current_user.role in ['admin', 'receptionist']:
            log_admin_action(current_user.id, 'delete_patient', 'patient', patient_id, 'Deleted from staff panel')
        conn.close()
        return jsonify({'success': True, 'message': 'Xóa người dùng thành công!'})
    except Exception as e:
        conn.close()
        return jsonify({'success': False, 'message': f'Lỗi: {str(e)}'})

# ==================== ROUTES QUẢN TRỊ (ADMIN ONLY) ====================

@app.route('/users')
@admin_required
def users():
    """Quản lý người dùng - chỉ admin"""
    return redirect('/admin/users')


@app.route('/admin/users/export')
@admin_required
def users_export():
    """Export user list to CSV with current filters."""
    q = request.args.get('q', '').strip()
    role = request.args.get('role', '').strip()

    where_parts = []
    params = []
    if q:
        where_parts.append('(username LIKE %s OR name LIKE %s OR email LIKE %s)')
        like_q = f"%{q}%"
        params.extend([like_q, like_q, like_q])
    if role:
        where_parts.append('role = %s')
        params.append(role)

    where_clause = ''
    if where_parts:
        where_clause = 'WHERE ' + ' AND '.join(where_parts)

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        f'SELECT id, username, role, name, email, phone, created_at FROM users {where_clause} ORDER BY created_at DESC',
        params
    )
    rows = cur.fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['id', 'username', 'role', 'name', 'email', 'phone', 'created_at'])
    for r in rows:
        writer.writerow([r['id'], r['username'], r['role'], r['name'], r['email'], r['phone'], r['created_at']])

    log_admin_action(current_user.id, 'export_users_csv', 'user', None, f'filters q={q};role={role}')
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename=users_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv'}
    )


@app.route('/api/admin/users/<int:user_id>/reset-password', methods=['POST'])
@app.route('/admin/users/<int:user_id>/reset-password', methods=['POST'])
@admin_required
def reset_user_password(user_id):
    """Admin resets a user's password and forces password change at next login."""
    if user_id == current_user.id:
        if is_api_request():
            return jsonify({'success': False, 'error': 'Không thể reset mật khẩu chính tài khoản admin đang đăng nhập.'}), 400
        flash('Không thể reset mật khẩu chính tài khoản admin đang đăng nhập.', 'error')
        return redirect(url_for('users'))

    alphabet = string.ascii_letters + string.digits
    temp_password = ''.join(secrets.choice(alphabet) for _ in range(10))

    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute('SELECT id, username, email FROM users WHERE id = %s', (user_id,))
        target = cur.fetchone()
        if not target:
            if is_api_request():
                return jsonify({'success': False, 'error': 'Không tìm thấy người dùng cần reset mật khẩu.'}), 404
            flash('Không tìm thấy người dùng cần reset mật khẩu.', 'error')
            return redirect(url_for('users'))

        cur.execute('''
            UPDATE users
            SET password = %s, force_password_change = 1
            WHERE id = %s
        ''', (hash_password(temp_password), user_id))
        conn.commit()

        log_admin_action(
            current_user.id,
            'reset_user_password',
            'user',
            user_id,
            f"Reset password for username={target['username']}"
        )

        # Try to send email notification
        user_email = target.get('email')
        email_sent = False
        if user_email:
            email_sent = send_password_reset_email(user_email, target['username'], temp_password)
        
        if email_sent:
            if is_api_request():
                return jsonify({'success': True, 'username': target['username'], 'email_sent': True, 'message': 'Đã reset mật khẩu và gửi email.'}), 200
            flash(f"✅ Đã reset mật khẩu cho user '{target['username']}' và gửi email thông báo.", 'success')
        else:
            if is_api_request():
                return jsonify({
                    'success': True,
                    'username': target['username'],
                    'email_sent': False,
                    'temp_password': temp_password,
                    'message': 'Đã reset mật khẩu. Email chưa gửi được hoặc chưa cấu hình email.'
                }), 200
            flash(f"⚠️  Đã reset mật khẩu cho user '{target['username']}'. Mật khẩu tạm thời: {temp_password} (Email không gửi được hoặc chưa cấu hình email)", 'warning')
    except Exception as e:
        conn.rollback()
        if is_api_request():
            return jsonify({'success': False, 'error': f'Lỗi khi reset mật khẩu: {str(e)}'}), 500
        flash(f'Lỗi khi reset mật khẩu: {str(e)}', 'error')
    finally:
        conn.close()

    if is_api_request():
        return jsonify({'success': True}), 200
    return redirect(url_for('users'))


@app.route('/admin/audit-logs')
@admin_required
def admin_audit_logs():
    """Admin audit logs with filtering and pagination."""
    return redirect(url_for('admin_users', tab='audit'))


@app.route('/admin/audit-logs/export')
@admin_required
def admin_audit_logs_export():
    """Export filtered audit logs to CSV."""
    q = request.args.get('q', '').strip()
    action = request.args.get('action', '').strip()
    target_type = request.args.get('target_type', '').strip()

    where_parts = []
    params = []
    if q:
        where_parts.append('(u.username LIKE %s OR l.details LIKE %s)')
        like_q = f"%{q}%"
        params.extend([like_q, like_q])
    if action:
        where_parts.append('l.action = %s')
        params.append(action)
    if target_type:
        where_parts.append('l.target_type = %s')
        params.append(target_type)

    where_clause = ''
    if where_parts:
        where_clause = 'WHERE ' + ' AND '.join(where_parts)

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(f'''
        SELECT l.id, l.created_at, u.username AS actor_username, l.action, l.target_type, l.target_id, l.details
        FROM admin_audit_logs l
        LEFT JOIN users u ON l.actor_user_id = u.id
        {where_clause}
        ORDER BY l.created_at DESC
    ''', params)
    rows = cur.fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['id', 'created_at', 'actor_username', 'action', 'target_type', 'target_id', 'details'])
    for r in rows:
        writer.writerow([r['id'], r['created_at'], r['actor_username'], r['action'], r['target_type'], r['target_id'], r['details']])

    log_admin_action(current_user.id, 'export_audit_logs_csv', 'admin_audit_logs', None, f'q={q};action={action};target_type={target_type}')
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename=audit_logs_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv'}
    )


@app.route('/api/admin/users', methods=['GET'])
def api_admin_users():
    if not current_user.is_authenticated or current_user.role != 'admin':
        return api_forbidden('Admin access required')

    q = request.args.get('q', '').strip()
    role = request.args.get('role', '').strip()
    page = max(1, request.args.get('page', 1, type=int))
    per_page = min(100, max(10, request.args.get('per_page', 20, type=int)))
    offset = (page - 1) * per_page

    where_parts = []
    params = []
    if q:
        like_q = f"%{q}%"
        where_parts.append('(username LIKE %s OR name LIKE %s OR email LIKE %s)')
        params.extend([like_q, like_q, like_q])
    if role:
        where_parts.append('role = %s')
        params.append(role)

    where_clause = ''
    if where_parts:
        where_clause = 'WHERE ' + ' AND '.join(where_parts)

    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(f'SELECT COUNT(*) AS cnt FROM users {where_clause}', params)
        total = cur.fetchone()['cnt']
        cur.execute(
            f'SELECT id, username, role, name, phone, email, force_password_change, created_at FROM users {where_clause} ORDER BY created_at DESC LIMIT %s OFFSET %s',
            params + [per_page, offset]
        )
        users = cur.fetchall()
        return jsonify({
            'items': users,
            'page': page,
            'per_page': per_page,
            'total': total,
            'total_pages': (total + per_page - 1) // per_page,
        })
    finally:
        conn.close()


@app.route('/api/admin/patients', methods=['GET'])
def api_admin_patients():
    if not current_user.is_authenticated or current_user.role not in ['admin', 'receptionist']:
        return api_forbidden('Staff access required')

    q = request.args.get('q', '').strip()
    page = max(1, request.args.get('page', 1, type=int))
    per_page = min(100, max(10, request.args.get('per_page', 20, type=int)))
    offset = (page - 1) * per_page

    where_clause = ''
    params = []
    if q:
        like_q = f"%{q}%"
        where_clause = 'WHERE (p.name LIKE %s OR p.phone LIKE %s OR p.email LIKE %s OR u.username LIKE %s)'
        params.extend([like_q, like_q, like_q, like_q])

    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(f'''
            SELECT COUNT(*) AS cnt
            FROM patients p
            LEFT JOIN users u ON p.user_id = u.id
            {where_clause}
        ''', params)
        total = cur.fetchone()['cnt']

        cur.execute(f'''
            SELECT p.id, p.name, p.phone, p.email, p.address, p.date_of_birth, p.gender,
                   p.user_id, p.created_at, u.username AS username, u.role AS role
            FROM patients p
            LEFT JOIN users u ON p.user_id = u.id
            {where_clause}
            ORDER BY p.created_at DESC
            LIMIT %s OFFSET %s
        ''', params + [per_page, offset])
        patients = cur.fetchall()
        return jsonify({
            'items': patients,
            'page': page,
            'per_page': per_page,
            'total': total,
            'total_pages': (total + per_page - 1) // per_page,
        })
    finally:
        conn.close()


@app.route('/api/admin/patients/export', methods=['GET'])
def api_admin_patients_export():
    if not current_user.is_authenticated or current_user.role not in ['admin', 'receptionist']:
        return api_forbidden('Staff access required')

    q = request.args.get('q', '').strip()
    where_clause = ''
    params = []
    if q:
        like_q = f"%{q}%"
        where_clause = 'WHERE (p.name LIKE %s OR p.phone LIKE %s OR p.email LIKE %s OR u.username LIKE %s)'
        params.extend([like_q, like_q, like_q, like_q])

    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(f'''
            SELECT p.id, p.name, p.phone, p.email, p.address, p.date_of_birth, p.gender,
                   p.user_id, p.created_at, u.username AS username, u.role AS role
            FROM patients p
            LEFT JOIN users u ON p.user_id = u.id
            {where_clause}
            ORDER BY p.created_at DESC
        ''', params)
        rows = cur.fetchall()
    finally:
        conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['id', 'name', 'phone', 'email', 'address', 'date_of_birth', 'gender', 'user_id', 'username', 'role', 'created_at'])
    for r in rows:
        writer.writerow([
            r['id'], r['name'], r['phone'], r['email'], r['address'], r['date_of_birth'],
            r['gender'], r['user_id'], r['username'], r['role'], r['created_at']
        ])

    log_admin_action(current_user.id, 'export_patients_csv', 'patient', None, f'q={q}')
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename=patients_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv'}
    )


@app.route('/api/admin/health-metrics', methods=['GET'])
def api_admin_health_metrics():
    if not current_user.is_authenticated or current_user.role not in ['admin', 'receptionist']:
        return api_forbidden('Staff access required')

    q = request.args.get('q', '').strip()
    sort = request.args.get('sort', 'created_at')
    order = request.args.get('order', 'desc').lower()
    page = max(1, request.args.get('page', 1, type=int))
    per_page = min(100, max(10, request.args.get('per_page', 20, type=int)))

    sort_map = {
        'created_at': 'h.created_at',
        'patient_name': 'p.name',
        'temperature': 'h.temperature',
        'heart_rate': 'h.heart_rate',
        'spo2': 'h.spo2'
    }
    sort_col = sort_map.get(sort, 'h.created_at')
    order_sql = 'ASC' if order == 'asc' else 'DESC'
    offset = (page - 1) * per_page

    where_clause = ''
    params = []
    if q:
        where_clause = 'WHERE (p.name LIKE %s OR h.symptoms LIKE %s)'
        like_q = f"%{q}%"
        params.extend([like_q, like_q])

    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(f'''
            SELECT COUNT(*) AS cnt
            FROM health_metrics h
            LEFT JOIN patients p ON h.patient_id = p.id
            {where_clause}
        ''', params)
        total = cur.fetchone()['cnt']

        cur.execute(f'''
            SELECT h.*, p.name as patient_name
            FROM health_metrics h
            LEFT JOIN patients p ON h.patient_id = p.id
            {where_clause}
            ORDER BY {sort_col} {order_sql}
            LIMIT %s OFFSET %s
        ''', params + [per_page, offset])
        metrics = cur.fetchall()
        return jsonify({
            'items': metrics,
            'page': page,
            'per_page': per_page,
            'total': total,
            'total_pages': (total + per_page - 1) // per_page,
        })
    finally:
        conn.close()


@app.route('/api/admin/audit-logs', methods=['GET'])
def api_admin_audit_logs():
    if not current_user.is_authenticated or current_user.role != 'admin':
        return api_forbidden('Admin access required')

    q = request.args.get('q', '').strip()
    action = request.args.get('action', '').strip()
    target_type = request.args.get('target_type', '').strip()
    page = max(1, request.args.get('page', 1, type=int))
    per_page = min(100, max(10, request.args.get('per_page', 20, type=int)))
    offset = (page - 1) * per_page

    where_parts = []
    params = []
    if q:
        like_q = f"%{q}%"
        where_parts.append('(u.username LIKE %s OR l.details LIKE %s)')
        params.extend([like_q, like_q])
    if action:
        where_parts.append('l.action = %s')
        params.append(action)
    if target_type:
        where_parts.append('l.target_type = %s')
        params.append(target_type)

    where_clause = ''
    if where_parts:
        where_clause = 'WHERE ' + ' AND '.join(where_parts)

    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(f'''
            SELECT COUNT(*) AS cnt
            FROM admin_audit_logs l
            LEFT JOIN users u ON l.actor_user_id = u.id
            {where_clause}
        ''', params)
        total = cur.fetchone()['cnt']

        cur.execute(f'''
            SELECT l.*, u.username AS actor_username
            FROM admin_audit_logs l
            LEFT JOIN users u ON l.actor_user_id = u.id
            {where_clause}
            ORDER BY l.created_at DESC
            LIMIT %s OFFSET %s
        ''', params + [per_page, offset])
        logs = cur.fetchall()

        return jsonify({
            'items': logs,
            'page': page,
            'per_page': per_page,
            'total': total,
            'total_pages': (total + per_page - 1) // per_page,
        })
    finally:
        conn.close()

# ==================== DASHBOARD DATA ====================

@app.route('/api/dashboard/stats')
@app.route('/dashboard_data')
@login_required
def dashboard_data():
    """Dữ liệu dashboard - phiên bản Health Tracker"""
    period = request.args.get('period', 'day')
    if period not in ['day', 'week', 'month']:
        period = 'day'

    if period == 'day':
        interval_expr = '1 DAY'
    elif period == 'week':
        interval_expr = '7 DAY'
    else:
        interval_expr = '30 DAY'

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT COUNT(*) as cnt FROM patients')
    total_patients = cur.fetchone()['cnt']
    cur.execute('SELECT COUNT(*) as cnt FROM health_metrics')
    total_metrics = cur.fetchone()['cnt']
    cur.execute('SELECT COUNT(*) as cnt FROM diagnoses')
    total_diagnoses = cur.fetchone()['cnt']
    cur.execute("""
        SELECT COUNT(*) as cnt FROM health_metrics 
        WHERE DATE(created_at) = CURDATE()
    """)
    today_records = cur.fetchone()['cnt']

    cur.execute(f'''
        SELECT COUNT(*) AS cnt
        FROM users
        WHERE role = 'patient' AND created_at >= DATE_SUB(NOW(), INTERVAL {interval_expr})
    ''')
    period_new_registrations = cur.fetchone()['cnt']

    cur.execute(f'''
        SELECT COUNT(*) AS cnt
        FROM diagnoses
        WHERE created_at >= DATE_SUB(NOW(), INTERVAL {interval_expr})
    ''')
    period_diagnoses = cur.fetchone()['cnt']

    cur.execute(f'''
        SELECT COUNT(*) AS cnt
        FROM health_metrics
        WHERE created_at >= DATE_SUB(NOW(), INTERVAL {interval_expr})
          AND (
            (bp_systolic IS NOT NULL AND bp_systolic >= 140)
            OR (temperature IS NOT NULL AND temperature >= 38)
            OR (spo2 IS NOT NULL AND spo2 < 95)
            OR (heart_rate IS NOT NULL AND heart_rate > 120)
          )
    ''')
    period_health_alerts = cur.fetchone()['cnt']

    cur.execute(f'''
        SELECT ROUND(AVG(risk_score), 1) AS avg_score
        FROM health_metrics
        WHERE created_at >= DATE_SUB(NOW(), INTERVAL {interval_expr})
          AND risk_score IS NOT NULL
    ''')
    avg_risk_score = cur.fetchone().get('avg_score')
    avg_risk_score = float(avg_risk_score) if avg_risk_score is not None else None

    cur.execute(f'''
        SELECT COUNT(*) AS cnt
        FROM (
            SELECT patient_id, MIN(risk_score) AS min_score
            FROM health_metrics
            WHERE created_at >= DATE_SUB(NOW(), INTERVAL {interval_expr})
              AND risk_score IS NOT NULL
            GROUP BY patient_id
        ) t
        WHERE t.min_score < 60
    ''')
    high_risk_users = cur.fetchone()['cnt']

    cur.execute('''
        SELECT id, name, email, symptoms, predicted, confidence, created_at
        FROM diagnoses
        ORDER BY created_at DESC
        LIMIT 5
    ''')
    recent_diagnoses = cur.fetchall()
    conn.close()

    return jsonify({
        'total_patients': total_patients,
        'total_diagnoses': total_diagnoses,
        'total_metrics': total_metrics,
        'today_records': today_records,
        'period': period,
        'period_new_registrations': period_new_registrations,
        'period_diagnoses': period_diagnoses,
        'period_health_alerts': period_health_alerts,
        'avg_risk_score': avg_risk_score,
        'high_risk_users': high_risk_users,
        'recent_diagnoses': [
            {
                'id': d['id'],
                'name': d['name'],
                'email': d['email'],
                'symptoms': d['symptoms'],
                'predicted': d['predicted'],
                'confidence': d['confidence'],
                'created_at': str(d['created_at'])
            }
            for d in recent_diagnoses
        ]
    })


@app.route('/api/dashboard/alerts')
@login_required
def dashboard_alerts():
    """Return recent high-risk health alerts for dashboard widgets."""
    limit = min(100, max(5, request.args.get('limit', 20, type=int)))

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('''
        SELECT h.id, h.patient_id, p.name AS patient_name, h.risk_score,
               h.bp_systolic, h.bp_diastolic, h.heart_rate, h.temperature,
               h.spo2, h.respiratory_rate, h.symptoms, h.created_at
        FROM health_metrics h
        LEFT JOIN patients p ON h.patient_id = p.id
        WHERE h.risk_score IS NOT NULL AND h.risk_score < 60
        ORDER BY h.created_at DESC
        LIMIT %s
    ''', (limit,))
    rows = cur.fetchall()
    conn.close()

    return jsonify({
        'items': rows,
        'total': len(rows),
        'threshold': 60,
    })


@app.route('/api/dashboard/reports')
@login_required
def dashboard_reports():
    """Return aggregated report data for charts and admin summary cards."""
    days = min(180, max(7, request.args.get('days', 30, type=int)))

    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute('''
        SELECT DATE(created_at) AS day,
               COUNT(*) AS total_metrics,
               ROUND(AVG(risk_score), 1) AS avg_risk
        FROM health_metrics
        WHERE created_at >= DATE_SUB(NOW(), INTERVAL %s DAY)
        GROUP BY DATE(created_at)
        ORDER BY day ASC
    ''', (days,))
    daily_metrics = cur.fetchall()

    cur.execute('''
        SELECT predicted, COUNT(*) AS total
        FROM diagnoses
        WHERE created_at >= DATE_SUB(NOW(), INTERVAL %s DAY)
        GROUP BY predicted
        ORDER BY total DESC
        LIMIT 10
    ''', (days,))
    top_diagnoses = cur.fetchall()

    cur.execute('''
        SELECT COUNT(*) AS total
        FROM ai_chat_logs
        WHERE created_at >= DATE_SUB(NOW(), INTERVAL %s DAY)
    ''', (days,))
    ai_chat_count = cur.fetchone().get('total', 0)

    conn.close()

    return jsonify({
        'days': days,
        'daily_metrics': daily_metrics,
        'top_diagnoses': top_diagnoses,
        'ai_chat_count': ai_chat_count,
    })

if __name__ == '__main__':
    print("📦 Đang khởi tạo MySQL database...")
    init_db()
    
    check_users()  # Kiểm tra users trong database
    print("🚀 Starting Flask application...")
    print("🏠 Trang chủ: http://localhost:5000")
    print("🔐 Đăng ký: http://localhost:5000/register") 
    print("🔐 Đăng nhập: http://localhost:5000/login")
    print("🧪 Diagnose: http://localhost:5000/diagnose")
    print("🌐 Health Tracker: http://localhost:5000/health")
    print("👨‍💼 Tài khoản admin đã được khởi tạo (nếu chưa tồn tại)")
    print("👩‍💼 Tài khoản reception đã được khởi tạo (nếu chưa tồn tại)")
    print("💾 Database: MySQL - medical_appointment")
    print("🧭 Registered diagnosis routes:")
    for rule in sorted(app.url_map.iter_rules(), key=lambda r: r.rule):
        if 'diagnose' in rule.rule or 'health' in rule.rule:
            print(f"   - {rule.rule} {sorted(rule.methods)}")
    app.run(debug=True, host='0.0.0.0', port=5000)