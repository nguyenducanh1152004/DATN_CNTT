"""
Tiện ích quản lý MySQL database - medical_appointment
Chạy: python migrate_db.py
"""
import os
import pymysql
import pymysql.cursors

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

MYSQL_CONFIG = {
    'host': os.environ.get('DB_HOST', 'localhost'),
    'user': os.environ.get('DB_USER', 'root'),
    'password': os.environ.get('DB_PASSWORD', ''),
    'database': os.environ.get('DB_NAME', 'medical_appointment'),
    'port': int(os.environ.get('DB_PORT', '3306')),
    'charset': 'utf8mb4',
    'cursorclass': pymysql.cursors.DictCursor
}

def show_tables():
    conn = pymysql.connect(**MYSQL_CONFIG)
    cur = conn.cursor()
    cur.execute("SHOW TABLES")
    tables = cur.fetchall()
    print("=== TABLES ===")
    for t in tables:
        table_name = list(t.values())[0]
        cur.execute(f"SELECT COUNT(*) as cnt FROM `{table_name}`")
        count = cur.fetchone()['cnt']
        print(f"  {table_name}: {count} rows")
    conn.close()

def show_users():
    conn = pymysql.connect(**MYSQL_CONFIG)
    cur = conn.cursor()
    cur.execute("SELECT id, username, role, name, email, created_at FROM users ORDER BY id")
    users = cur.fetchall()
    print("\n=== USERS ===")
    for u in users:
        print(f"  ID:{u['id']} | {u['username']} | {u['role']} | {u['name']} | {u['email']}")
    conn.close()

def show_patients():
    conn = pymysql.connect(**MYSQL_CONFIG)
    cur = conn.cursor()
    cur.execute("SELECT id, name, phone, email, gender, created_at FROM patients ORDER BY id")
    patients = cur.fetchall()
    print(f"\n=== PATIENTS ({len(patients)}) ===")
    for p in patients:
        print(f"  ID:{p['id']} | {p['name']} | {p['phone']} | {p['email']}")
    conn.close()

def show_diagnoses():
    conn = pymysql.connect(**MYSQL_CONFIG)
    cur = conn.cursor()
    cur.execute("SELECT id, name, symptoms, predicted, confidence, created_at FROM diagnoses ORDER BY created_at DESC LIMIT 10")
    rows = cur.fetchall()
    print(f"\n=== RECENT DIAGNOSES (last 10) ===")
    for r in rows:
        print(f"  ID:{r['id']} | {r['name']} | {r['predicted']} ({r['confidence']:.1%}) | {r['created_at']}")
    conn.close()

def drop_doctors_table():
    """Xóa bảng doctors nếu tồn tại"""
    conn = pymysql.connect(**MYSQL_CONFIG)
    cur = conn.cursor()
    cur.execute("DROP TABLE IF EXISTS doctors")
    conn.commit()
    print("\n✅ Đã xóa bảng doctors")
    conn.close()

if __name__ == '__main__':
    print("📊 Medical Health Tracker - MySQL Database Info")
    print("=" * 50)
    show_tables()
    show_users()
    show_patients()
    show_diagnoses()
    
    # Xóa bảng doctors (không cần thiết nữa)
    drop_doctors_table()
    print("\n✅ Done!")
