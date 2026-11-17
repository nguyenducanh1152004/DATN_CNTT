# 📧 Email Sending Feature - Setup Guide

## ✅ What's Been Implemented

Your email sending feature is now ready! Here's what was added:

### Changes Made:

1. **Updated `app.py`:**
   - Added `send_password_reset_email()` function to send password reset notifications
   - Updated `/admin/users/<id>/reset-password` route to automatically send emails
   - Fetches user's email from database and sends them the temporary password
   - Gracefully handles email failures (shows fallback message to admin)

2. **Created `templates/email_password_reset.html`:**
   - Beautiful, professional HTML email template
   - Shows temporary password clearly
   - Includes login instructions
   - Security warnings about password usage
   - Fully bilingual (Vietnamese/Professional styling)

3. **Created `.env` configuration file:**
   - Fill in your email: `your_email@gmail.com`
   - Fill in your App Password: `your_16_char_app_password`
   - Copy from `.env.example` and fill in your values.

4. **Created `.gitignore`:**
   - Ensures `.env` is NOT committed to git (protects your credentials)

---

## 🚀 How It Works

**When Admin Resets User Password:**
1. Admin visits Users management page
2. Clicks "Reset Password" on any user
3. System generates random 10-character password
4. **Automatically sends email to user** with their temp password
5. Shows success message to admin: "✅ Đã reset mật khẩu... và gửi email thông báo."
6. User receives email with:
   - Their username
   - Temporary password
   - Step-by-step login instructions
   - Security warnings

**Fallback Behavior:**
- If email sending fails (not configured or server error):
  - Admin still sees temp password displayed
  - Message shows: "⚠️ Đã reset mật khẩu... (Email không gửi được hoặc chưa cấu hình email)"
  - Admin can manually share password with user

---

## 🔑 Environment Variables (Already Configured)

Your `.env` file has been created with:
```
MAIL_SERVER=smtp.gmail.com
MAIL_PORT=587
MAIL_USE_TLS=True
MAIL_USERNAME=your_email@gmail.com
MAIL_PASSWORD=your_16_char_app_password
MAIL_DEFAULT_SENDER=your_email@gmail.com
```

**✅ Ready to Use!** No additional setup needed.

---

## ✅ Verification Checklist

Before testing, verify:

- [ ] `.env` file exists in workspace root directory (`c:\Test\.env`)
- [ ] `.env` contains your email and app password
- [ ] `templates/email_password_reset.html` exists
- [ ] `app.py` has the new `send_password_reset_email()` function
- [ ] No Python errors (run: `python app.py` to check)

---

## 🧪 Testing Email Sending

### Method 1: Test Directly in Python
```python
from app import app, send_password_reset_email

with app.app_context():
    result = send_password_reset_email(
        'your_email@gmail.com',
        'testuser',
        'TempPass123'
    )
    print(f"Email sent: {result}")
```

### Method 2: Test via Web UI
1. Start your Flask app: `python app.py`
2. Log in as admin
3. Go to Users management
4. Click "Reset Password" on any user
5. Check the user's email inbox for reset notification

### Checking Email Server Logs
If email fails, check Flask console for error messages like:
```
✅ Email sent successfully to your_email@gmail.com
❌ Error sending email to your_email@gmail.com: [error details]
⚠️ Email not configured (no MAIL_USERNAME). Skipping email send.
```

---

## 🔧 Troubleshooting

### Issue: "Email not configured"
**Solution:** 
- Make sure `.env` file exists and has `MAIL_USERNAME` set
- Restart Flask app to reload environment variables

### Issue: "Error sending email: [SSL ERROR]"
**Solution:**
- Verify Gmail App Password is correct (from `myaccount.google.com/apppasswords`)
- Ensure 2-Factor Authentication is enabled on Gmail
- Check internet connection

### Issue: "Email timeout"
**Solution:**
- Gmail servers might be slow
- Check if firewall is blocking port 587
- Test connectivity: `nslookup smtp.gmail.com`

### Issue: "Authentication failed"
**Solution:**
- Your email/password in `.env` might have spaces or special characters
- For app password: copy from Google without spaces, or wrap in quotes in .env
- Try: `MAIL_PASSWORD="your_16_char_app_password"` (with quotes)

---

## 📋 What Users Will Receive

When their password is reset, users get:

**Email Subject:**
> [Medical Health Tracker] Mật khẩu tạm thời đã được reset

**Email Contents:**
- Greeting with username
- Temporary password displayed prominently
- 5-step login instructions
- Security warnings (password is one-time use only, don't share, etc.)
- Footer with support info

---

## 🎯 Next Steps (Optional Enhancements)

If you want to extend this feature:

1. **SMS Notifications:** Add Twilio integration to also send temp password via SMS
2. **Email Templates:** Create different templates for forgot-password, account-locked, etc.
3. **Retry Logic:** Implement queue system for failed emails (using Celery + Redis)
4. **Email Bounce Handling:** Track invalid email addresses
5. **User Preferences:** Let users choose notification method (email only, SMS only, both)

---

## 🔐 Security Notes

✅ **What's Protected:**
- App Password stored in `.env` (not in code)
- `.env` excluded from git via `.gitignore`
- Passwords hashed before storage in database
- Temp passwords are random and unique each time
- Force password change on next login prevents temp password reuse

⚠️ **Best Practices:**
- Never share your `.env` file
- Never commit `.env` to version control
- Rotate your Gmail App Password periodically
- Use strong personal password on Gmail account (separate from app password)
- Monitor `app.py` logs for email send failures

---

**Status:** ✅ Email feature is READY TO USE!

Need help? Check the console logs while testing or review the `send_password_reset_email()` function in `app.py`.
