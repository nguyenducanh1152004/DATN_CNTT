from app import app, init_db, check_users


if __name__ == '__main__':
    print('📦 Initializing MySQL database...')
    init_db()
    check_users()
    print('🚀 Starting Flask application...')
    app.run(debug=True, host='0.0.0.0', port=5000)
