# config.py
# ------------------------------------------
# Stores all configuration settings
# ------------------------------------------

SECRET_KEY = "smartcart_secret_key"

# MySQL Database Configuration
DB_HOST = "localhost"
DB_USER = "root"
DB_PASSWORD = "Pavan@2010"  # <-- Change to your MySQL password
DB_NAME = "smartcart_db"

# Email SMTP Settings (For Day 2 OTP)
MAIL_SERVER = 'smtp.gmail.com'
MAIL_PORT = 587
MAIL_USE_TLS = True
MAIL_USERNAME = 'd.pavankumar52956@gmail.com'  # <-- Change to your Gmail
MAIL_PASSWORD = 'kpku vlrs uhaf lrtv'  # <-- Change to your 16-digit App Password

#keys payment day12
RAZORPAY_KEY_ID = "rzp_test_SZ0R9ft1T9qfRz"
RAZORPAY_KEY_SECRET = "0z6vDq4Mf6QGQ3LomcUGOa8v"