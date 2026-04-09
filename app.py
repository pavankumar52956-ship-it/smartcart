from flask import Flask, render_template, request, jsonify, url_for, redirect, session, flash
from flask_mail import Mail, Message
from werkzeug.utils import secure_filename
import sqlite3  # Switched from mysql.connector
import bcrypt
import random
import config
import os
from xhtml2pdf import pisa
from io import BytesIO
from flask import make_response

app = Flask(__name__)
app.secret_key = config.SECRET_KEY

# Ensure upload folders exist
UPLOAD_FOLDER = 'static/uploads/product_images'
ADMIN_UPLOAD_FOLDER = 'static/uploads/admin_profiles'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(ADMIN_UPLOAD_FOLDER, exist_ok=True)

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['ADMIN_UPLOAD_FOLDER'] = ADMIN_UPLOAD_FOLDER

app.config['MAIL_SERVER'] = config.MAIL_SERVER
app.config['MAIL_PORT'] = config.MAIL_PORT
app.config['MAIL_USE_TLS'] = config.MAIL_USE_TLS
app.config['MAIL_USERNAME'] = config.MAIL_USERNAME
app.config['MAIL_PASSWORD'] = config.MAIL_PASSWORD

mail = Mail(app)

# ---------------- SQLITE DB CONNECTION -------------------
def get_db_connection():
    # Use absolute path for stability on PythonAnywhere
    base_dir = os.path.dirname(os.path.abspath(__file__))
    db_path = os.path.join(base_dir, 'smartcart.db')
    
    conn = sqlite3.connect(db_path)
    # This allows us to access data by column name: row['email']
    conn.row_factory = sqlite3.Row 
    return conn

# =================================================================
# SHARED FORGOT PASSWORD LOGIC (USER & ADMIN)
# =================================================================

@app.route('/user/forgot-password', methods=['GET', 'POST'])
def user_forgot_password():
    if request.method == 'POST':
        email = request.form['email']
        conn = get_db_connection()
        cursor = conn.cursor()  # dictionary=True removed
        
        # SQLite uses '?' instead of '%s'
        cursor.execute("SELECT * FROM users WHERE email=?", (email,))
        user = cursor.fetchone()
        
        if user:
            otp = random.randint(100000, 999999)
            session['reset_email'], session['reset_otp'], session['reset_type'] = email, otp, 'user'
            msg = Message("User Password Reset OTP", sender=config.MAIL_USERNAME, recipients=[email])
            msg.body = f"Your OTP is: {otp}"
            mail.send(msg)
            flash("OTP sent to your email!", "info")
            conn.close() # Always close connection
            return redirect('/reset-password-verify')
        
        conn.close()
        flash("Email not found!", "danger")
    return render_template("user/forgot_password.html", title="User")

@app.route('/admin/forgot-password', methods=['GET', 'POST'])
def admin_forgot_password():
    if request.method == 'POST':
        email = request.form['email']
        conn = get_db_connection()
        cursor = conn.cursor() # dictionary=True removed
        
        # SQLite uses '?' instead of '%s'
        cursor.execute("SELECT * FROM admin WHERE email=?", (email,))
        admin = cursor.fetchone()
        
        if admin:
            otp = random.randint(100000, 999999)
            session['reset_email'], session['reset_otp'], session['reset_type'] = email, otp, 'admin'
            msg = Message("Admin Password Reset OTP", sender=config.MAIL_USERNAME, recipients=[email])
            msg.body = f"Security OTP: {otp}"
            mail.send(msg)
            flash("Admin OTP sent!", "warning")
            conn.close() # Always close connection
            return redirect('/reset-password-verify')
            
        conn.close()
        flash("Admin email not found!", "danger")
    return render_template("user/forgot_password.html", title="Admin")

@app.route('/reset-password-verify', methods=['GET', 'POST'])
def reset_password_verify():
    if 'reset_email' not in session: 
        return redirect('/')
        
    if request.method == 'POST':
        # Ensure OTP comparison is consistent
        if str(request.form['otp']) == str(session.get('reset_otp')):
            hashed_pw = bcrypt.hashpw(request.form['password'].encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
            
            # Determine target table
            table = 'admin' if session['reset_type'] == 'admin' else 'users'
            
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # SQLite: Swap %s for ?
            # Note: We use f-string for {table} because table names cannot be parameterized,
            # but we use ? for the actual data values.
            cursor.execute(f"UPDATE {table} SET password=? WHERE email=?", (hashed_pw, session['reset_email']))
            
            conn.commit()
            r_type = session['reset_type']
            
            # Close connection before redirecting
            conn.close()
            
            session.clear()
            flash("Password updated successfully!", "success")
            return redirect('/admin-login' if r_type == 'admin' else '/user-login')
        
        flash("Invalid OTP! Please try again.", "danger")
        
    return render_template("user/reset_password.html")

# ================================================================
# SUPER ADMIN: APPROVAL SYSTEM
# ================================================================

# ================================================================
# SUPER ADMIN: APPROVAL SYSTEM (FIXED - NO created_at)
# ================================================================

@app.route('/admin/manage-approvals')
def manage_approvals():
    # Security check: Only the main admin should see this
    if 'admin_id' not in session:
        return redirect('/admin-login')

    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed
    
    # SQLite uses '?' if there were parameters, but this is a straight query
    cursor.execute("SELECT admin_id, name, email FROM admin WHERE is_approved = 0")
    pending_admins = cursor.fetchall()
    
    conn.close()
    return render_template("admin/manage_approvals.html", pending=pending_admins)

@app.route('/admin/approve-now/<int:target_id>')
def approve_now(target_id):
    if 'admin_id' not in session: 
        return redirect('/admin-login')

    conn = get_db_connection()
    cursor = conn.cursor()
    
    # SQLite: Changed %s to ?
    cursor.execute("UPDATE admin SET is_approved = 1 WHERE admin_id = ?", (target_id,))
    conn.commit()
    
    conn.close()
    
    flash("Staff member approved successfully!", "success")
    return redirect('/admin/manage-approvals')


# =================================================================
# DAY 1: HOME & SETUP
# =================================================================

@app.route('/')
def home():
    search_query = request.args.get('search', '')
    category_filter = request.args.get('category', '')

    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed

    # 1. Fetch categories for the filter dropdown
    cursor.execute("SELECT DISTINCT category FROM products")
    categories = cursor.fetchall()

    # 2. Build Search & Filter Query
    query = "SELECT * FROM products WHERE 1=1"
    params = []

    if search_query:
        # SQLite uses '?' instead of '%s'
        query += " AND name LIKE ?"
        params.append("%" + search_query + "%")

    if category_filter and category_filter != 'All Categories':
        # SQLite uses '?' instead of '%s'
        query += " AND category = ?"
        params.append(category_filter)

    # Execute the dynamic query with params tuple
    cursor.execute(query, tuple(params))
    products = cursor.fetchall()

    conn.close()
    
    return render_template("index.html", products=products, categories=categories)

# =================================================================
# DAY 2: ADMIN SIGNUP & OTP VERIFICATION
# =================================================================

@app.route('/admin-signup', methods=['GET', 'POST'])
def admin_signup():
    if request.method == "GET":
        return render_template("admin/admin_signup.html")

    name = request.form['name']
    email = request.form['email']

    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed
    
    # SQLite uses '?' instead of '%s'
    cursor.execute("SELECT admin_id FROM admin WHERE email=?", (email,))
    if cursor.fetchone():
        conn.close()
        flash("This email is already registered!", "danger")
        return redirect('/admin-signup')

    session['signup_name'] = name
    session['signup_email'] = email
    otp = random.randint(100000, 999999)
    session['otp'] = otp

    message = Message(subject="SmartCart Admin OTP", 
                      sender=config.MAIL_USERNAME, 
                      recipients=[email])
    message.body = f"Your OTP for Admin Registration is: {otp}"
    mail.send(message)

    conn.close()
    flash("OTP sent to your email!", "success")
    return redirect('/verify-otp')

@app.route('/verify-otp', methods=['GET', 'POST'])
def verify_otp():
    if request.method == "GET":
        return render_template("admin/verify_otp.html")

    user_otp = request.form['otp']
    password = request.form['password']

    if str(session.get('otp')) != str(user_otp):
        flash("Invalid OTP. Try again!", "danger")
        return redirect('/verify-otp')

    # Ensure hashed password is a string for SQLite storage
    hashed_password = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

    conn = get_db_connection()
    cursor = conn.cursor()
    
    # SQLite: Changed %s to ?
    cursor.execute("INSERT INTO admin (name, email, password, is_approved) VALUES (?, ?, ?, 0)",
                   (session['signup_name'], session['signup_email'], hashed_password))
    conn.commit()
    conn.close()

    # 2. SEND ALERT MAIL TO SUPER ADMIN
    try:
        new_admin_email = session['signup_email']
        new_admin_name = session['signup_name']
        
        alert_msg = Message(subject="New Admin Approval Required!",
                            sender=config.MAIL_USERNAME,
                            recipients=[config.MAIL_USERNAME])
        
        alert_msg.body = f"""
        Hello Super Admin,
        
        A new user has registered as an Admin:
        Name: {new_admin_name}
        Email: {new_admin_email}
        
        The account is currently PENDING. Please log in to your dashboard to approve them.
        """
        mail.send(alert_msg)
    except Exception as e:
        print(f"Alert email failed: {e}")

    session.clear() 
    flash("Registration successful! Account pending Super Admin approval.", "warning")
    return redirect('/admin-login')

# =================================================================
# DAY 3: ADMIN LOGIN, LOGOUT & DASHBOARD
# =================================================================

@app.route('/admin-login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'GET':
        return render_template("admin/admin_login.html")

    email = request.form['email']
    password = request.form['password']

    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed
    
    # SQLite uses '?' instead of '%s'
    cursor.execute("SELECT * FROM admin WHERE email=?", (email,))
    admin = cursor.fetchone()
    conn.close()

    if admin:
        # 1. Check if password is correct (SQLite Rows can be accessed like dictionaries)
        if bcrypt.checkpw(password.encode('utf-8'), admin['password'].encode('utf-8')):
            
            # 2. Check approval status (0 = Pending, 1 = Approved)
            if admin['is_approved'] == 0:
                flash("Your account is pending approval from the Super Admin.", "warning")
                return redirect('/admin-login')

            # 3. If approved, proceed to login
            session['admin_id'] = admin['admin_id']
            session['admin_name'] = admin['name']
            flash("Login Successful!", "success")
            return redirect('/admin-dashboard')
        else:
            flash("Incorrect password!", "danger")
    else:
        flash("Email not found!", "danger")
    
    return redirect('/admin-login')

@app.route('/admin-dashboard')
def admin_dashboard():
    # Session check remains the same
    if 'admin_id' not in session:
        flash("Please login first!", "danger")
        return redirect('/admin-login')
    return render_template("admin/dashboard.html", admin_name=session['admin_name'])

@app.route('/admin-logout')
def admin_logout():
    session.clear()
    flash("Logged out successfully.", "info")
    return redirect('/admin-login')

# =================================================================
# DAY 4: ADD PRODUCT (IMAGE UPLOAD + DB INSERT)
# =================================================================

@app.route('/admin/add-item', methods=['GET', 'POST'])
def add_item():
    if 'admin_id' not in session:
        return redirect('/admin-login')

    if request.method == 'POST':
        name = request.form['name']
        description = request.form['description']
        category = request.form['category']
        price = request.form['price']
        image_file = request.files['image']

        if image_file.filename == '':
            flash("No image selected!", "danger")
            return redirect(request.url)

        # File saving logic (stays the same)
        filename = secure_filename(image_file.filename)
        unique_filename = str(random.randint(1000, 9999)) + "_" + filename
        image_path = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)
        image_file.save(image_path)

        conn = get_db_connection()
        cursor = conn.cursor()
        
        # SQLite: Swapped %s for ?
        cursor.execute(
            "INSERT INTO products (name, description, category, price, image) VALUES (?, ?, ?, ?, ?)",
            (name, description, category, price, unique_filename)
        )
        
        conn.commit()
        conn.close()

        flash("Product added successfully!", "success")
        return redirect('/admin/item-list')

    return render_template("admin/add_item.html")

# =================================================================
# DAY 5: SINGLE PRODUCT VIEW
# =================================================================

@app.route('/admin/view-item/<int:item_id>')
def view_item(item_id):
    if 'admin_id' not in session:
        return redirect('/admin-login')

    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed
    
    # SQLite uses '?' instead of '%s'
    cursor.execute("SELECT * FROM products WHERE product_id = ?", (item_id,))
    product = cursor.fetchone()
    
    conn.close()

    if not product:
        flash("Product not found!", "danger")
        return redirect('/admin/item-list')

    return render_template("admin/view_item.html", product=product)

# =================================================================
# DAY 6: UPDATE & DELETE PRODUCT
# =================================================================

@app.route('/admin/update-item/<int:item_id>', methods=['GET', 'POST'])
def update_item(item_id):
    if 'admin_id' not in session: 
        return redirect('/admin-login')
    
    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed

    if request.method == 'GET':
        # SQLite uses '?' instead of '%s'
        cursor.execute("SELECT * FROM products WHERE product_id = ?", (item_id,))
        product = cursor.fetchone()
        conn.close()
        return render_template("admin/update_item.html", product=product)

    # POST Update Logic
    name = request.form['name']
    desc = request.form['description']
    cat = request.form['category']
    price = request.form['price']
    new_img = request.files['image']

    # Get old image name first
    cursor.execute("SELECT image FROM products WHERE product_id = ?", (item_id,))
    row = cursor.fetchone()
    old_img_name = row['image']
    final_img = old_img_name

    # Check if a new image was uploaded
    if new_img and new_img.filename != "":
        final_img = str(random.randint(1000, 9999)) + "_" + secure_filename(new_img.filename)
        new_img.save(os.path.join(app.config['UPLOAD_FOLDER'], final_img))
        
        # Delete the actual file from storage
        old_path = os.path.join(app.config['UPLOAD_FOLDER'], old_img_name)
        if os.path.exists(old_path): 
            os.remove(old_path)

    # Perform the update
    cursor.execute(
        "UPDATE products SET name=?, description=?, category=?, price=?, image=? WHERE product_id=?",
        (name, desc, cat, price, final_img, item_id)
    )
    conn.commit()
    conn.close()
    
    flash("Product updated successfully!", "success")
    return redirect('/admin/item-list')

@app.route('/admin/delete-item/<int:item_id>')
def delete_item(item_id):
    if 'admin_id' not in session: 
        return redirect('/admin-login')
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Get image name to delete file from folder
    cursor.execute("SELECT image FROM products WHERE product_id = ?", (item_id,))
    product = cursor.fetchone()
    
    if product:
        img_path = os.path.join(app.config['UPLOAD_FOLDER'], product['image'])
        if os.path.exists(img_path): 
            os.remove(img_path)
            
        # Delete from database
        cursor.execute("DELETE FROM products WHERE product_id = ?", (item_id,))
        conn.commit()
        flash("Product deleted successfully!", "success")
    
    conn.close()
    return redirect('/admin/item-list')

# =================================================================
# DAY 7: PRODUCT LISTING WITH SEARCH & CATEGORY FILTER
# =================================================================

@app.route('/admin/item-list')
def item_list():
    if 'admin_id' not in session:
        flash("Please login first!", "danger")
        return redirect('/admin-login')

    search_query = request.args.get('search', '')
    category_filter = request.args.get('category', '')

    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed

    # 1. Fetch categories for the filter dropdown
    cursor.execute("SELECT DISTINCT category FROM products")
    categories = cursor.fetchall()

    # 2. Build dynamic search/filter query
    query = "SELECT * FROM products WHERE 1=1"
    params = []

    if search_query:
        # SQLite uses '?' instead of '%s'
        query += " AND name LIKE ?"
        params.append("%" + search_query + "%")

    if category_filter:
        # SQLite uses '?' instead of '%s'
        query += " AND category = ?"
        params.append(category_filter)

    # Execute with params converted to tuple
    cursor.execute(query, tuple(params))
    products = cursor.fetchall()

    conn.close()
    
    return render_template("admin/item_list.html", products=products, categories=categories)

# =================================================================
# DAY 8: ADMIN PROFILE MANAGEMENT (GET & POST)
# =================================================================

@app.route('/admin/profile', methods=['GET', 'POST'])
def admin_profile():
    if 'admin_id' not in session:
        return redirect('/admin-login')

    admin_id = session['admin_id']
    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed

    # --- GET: Display Profile Info ---
    if request.method == 'GET':
        # SQLite uses '?' instead of '%s'
        cursor.execute("SELECT * FROM admin WHERE admin_id = ?", (admin_id,))
        admin = cursor.fetchone()
        conn.close()
        return render_template("admin/admin_profile.html", admin=admin)

    # --- POST: Update Profile Logic ---
    name = request.form['name']
    email = request.form['email']
    new_password = request.form['password']
    new_image = request.files['profile_image']

    cursor.execute("SELECT * FROM admin WHERE admin_id = ?", (admin_id,))
    admin_data = cursor.fetchone()

    # 1. Update password only if entered
    if new_password:
        # Decode to string for SQLite compatibility
        hashed_pw = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    else:
        hashed_pw = admin_data['password']

    # 2. Process new profile image if uploaded
    # Check if column exists in your schema; if not, SQLite will ignore or error
    final_image_name = admin_data['profile_image'] if 'profile_image' in admin_data.keys() else None
    
    if new_image and new_image.filename != "":
        new_filename = secure_filename(new_image.filename)
        final_image_name = str(random.randint(1000, 9999)) + "_" + new_filename
        
        # Save new image
        image_path = os.path.join(app.config['ADMIN_UPLOAD_FOLDER'], final_image_name)
        new_image.save(image_path)

        # Delete old image if it exists
        if admin_data['profile_image']:
            old_image_path = os.path.join(app.config['ADMIN_UPLOAD_FOLDER'], admin_data['profile_image'])
            if os.path.exists(old_image_path):
                os.remove(old_image_path)

    # 3. Update Database (Swapped %s for ?)
    cursor.execute("""
        UPDATE admin SET name=?, email=?, password=?, profile_image=?
        WHERE admin_id=?
    """, (name, email, hashed_pw, final_image_name, admin_id))

    conn.commit()
    conn.close()

    # Update session name for the greeting in dashboard
    session['admin_name'] = name  
    flash("Profile updated successfully!", "success")
    return redirect('/admin/profile')

# =================================================================
# DAY 9: USER AUTHENTICATION (SIGNUP WITH OTP, LOGIN, DASHBOARD)
# =================================================================

@app.route('/user-register', methods=['GET', 'POST'])
def user_register():
    if request.method == 'GET':
        return render_template("user/user_register.html")

    name = request.form['name']
    email = request.form['email']
    password = request.form['password']

    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed
    
    # SQLite: Changed %s to ?
    cursor.execute("SELECT * FROM users WHERE email=?", (email,))
    if cursor.fetchone():
        conn.close()
        flash("Email already registered!", "danger")
        return redirect('/user-register')

    # 1. Store data in session temporarily
    session['temp_user_name'] = name
    session['temp_user_email'] = email
    # Hashed password already decoded to string here for SQLite
    session['temp_user_pw'] = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

    # 2. Generate and Send OTP
    otp = random.randint(100000, 999999)
    session['user_otp'] = otp

    msg = Message("SmartCart User Verification", 
                  sender=config.MAIL_USERNAME, 
                  recipients=[email])
    msg.body = f"Your SmartCart verification code is: {otp}"
    mail.send(msg)

    conn.close()
    flash("Verification OTP sent to your email!", "info")
    return redirect('/user-verify')


@app.route('/user-verify', methods=['GET', 'POST'])
def user_verify():
    if request.method == 'GET':
        return render_template("user/user_verify.html")

    user_otp = request.form['otp']

    # 3. Check if OTP matches
    if str(session.get('user_otp')) == str(user_otp):
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # 4. Save verified user to SQLite (Changed %s to ?)
        cursor.execute(
            "INSERT INTO users (name, email, password) VALUES (?, ?, ?)",
            (session['temp_user_name'], session['temp_user_email'], session['temp_user_pw'])
        )
        conn.commit()
        conn.close()

        # Clear temporary session data
        session.pop('user_otp', None)
        session.pop('temp_user_name', None)
        session.pop('temp_user_email', None)
        session.pop('temp_user_pw', None)

        flash("Registration successful! Please login.", "success")
        return redirect('/user-login')
    else:
        flash("Invalid OTP! Please try again.", "danger")
        return redirect('/user-verify')


@app.route('/user-login', methods=['GET', 'POST'])
def user_login():
    if request.method == 'GET':
        return render_template("user/user_login.html")

    email = request.form['email']
    password = request.form['password']
    
    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed
    
    # SQLite: Swapped %s for ?
    cursor.execute("SELECT * FROM users WHERE email=?", (email,))
    user = cursor.fetchone()
    conn.close()

    if user and bcrypt.checkpw(password.encode('utf-8'), user['password'].encode('utf-8')):
        session['user_id'] = user['user_id']
        session['user_name'] = user['name']
        flash("Login successful!", "success")
        return redirect('/user-dashboard')
    
    flash("Invalid email or password", "danger")
    return redirect('/user-login')


@app.route('/user/profile')
def user_profile():
    if 'user_id' not in session:
        return redirect('/user-login')
    
    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed
    
    # SQLite: Swapped %s for ? to get the specific user
    cursor.execute("SELECT name, email FROM users WHERE user_id = ?", (session['user_id'],))
    user_data = cursor.fetchone()
    
    # Fetch categories for the navigation/dropdown
    cursor.execute("SELECT DISTINCT category FROM products")
    categories = cursor.fetchall()
    
    conn.close()
    
    return render_template("user/profile.html", 
                           user=user_data, 
                           categories=categories,
                           user_name=session.get('user_name'))

@app.route('/user/edit-profile', methods=['GET', 'POST'])
def edit_profile():
    if 'user_id' not in session:
        return redirect('/user-login')

    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed

    if request.method == 'POST':
        # Get data from form
        new_name = request.form.get('name')
        new_email = request.form.get('email')

        # SQLite: Swapped %s for ?
        cursor.execute("UPDATE users SET name = ?, email = ? WHERE user_id = ?", 
                       (new_name, new_email, session['user_id']))
        conn.commit()
        conn.close()
        
        # Update session name so the Navbar changes immediately
        session['user_name'] = new_name
        
        flash("Profile updated successfully!", "success")
        return redirect('/user/profile')

    # GET request: Show current data in form (Swapped %s for ?)
    cursor.execute("SELECT name, email FROM users WHERE user_id = ?", (session['user_id'],))
    user_data = cursor.fetchone()
    
    conn.close()
    
    return render_template("user/edit_profile.html", user=user_data, user_name=session.get('user_name'))


@app.route('/user-dashboard')
def user_dashboard():
    # 1. Session Check
    if 'user_id' not in session:
        return redirect('/user-login')

    # 2. Get Search and Category from the URL
    search_query = request.args.get('search', '')
    category_filter = request.args.get('category', '')

    conn = get_db_connection()
    cursor = conn.cursor()

    # 3. Fetch Categories for the dropdown menu
    cursor.execute("SELECT DISTINCT category FROM products")
    categories = cursor.fetchall()

    # 4. Build Dynamic Query (Base Query)
    query = "SELECT * FROM products WHERE 1=1"
    params = []

    # 5. Apply Search Filter (SQLite uses ?)
    if search_query:
        query += " AND name LIKE ?"
        params.append("%" + search_query + "%")

    # 6. Apply Category Filter (SQLite uses ?)
    if category_filter and category_filter != 'All Categories':
        query += " AND category = ?"
        params.append(category_filter)

    # 7. Execute using tuple for parameters
    cursor.execute(query, tuple(params))
    products = cursor.fetchall()

    conn.close()

    # 8. Return template
    return render_template("user/user_home.html", 
                           user_name=session.get('user_name'), 
                           products=products, 
                           categories=categories)


@app.route('/user-logout')
def user_logout():
    # Remove user data from session
    session.pop('user_id', None)
    session.pop('user_name', None)
    
    # Optional: Clear the entire session for security
    # session.clear() 

    flash("Logged out successfully!", "success")
    return redirect('/user-login')

# =================================================================
# DAY 10: USER PRODUCT GALLERY & DETAILS
# =================================================================

@app.route('/user/products')
def user_products():
    # 1. Security Check
    if 'user_id' not in session:
        return redirect('/user-login')

    # 2. Capture Search Inputs
    search = request.args.get('search', '').strip()
    cat_filter = request.args.get('category', 'All Categories')

    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed

    # 3. Fetch Navbar Data
    cursor.execute("SELECT DISTINCT category FROM products")
    categories = cursor.fetchall()
    
    user_name = session.get('user_name', 'User')

    # 4. Dynamic SQLite Construction
    query = "SELECT * FROM products WHERE 1=1"
    params = []

    if search:
        # SQLite uses '?' instead of '%s'
        query += " AND name LIKE ?"
        params.append(f"%{search}%")

    if cat_filter and cat_filter != 'All Categories':
        query += " AND category = ?"
        params.append(cat_filter)

    # Execute with params as a tuple
    cursor.execute(query, tuple(params))
    products = cursor.fetchall()
    
    conn.close()

    # 5. Return template
    return render_template("user/user_products.html", 
                           products=products, 
                           categories=categories, 
                           user_name=user_name)

@app.route('/user/product/<int:product_id>')
def user_product_details(product_id):
    # 1. Security Check
    if 'user_id' not in session:
        return redirect('/user-login')

    # 2. Navbar Search Logic
    search_query = request.args.get('search', '')
    category_filter = request.args.get('category', '')
    if search_query or (category_filter and category_filter != 'All Categories'):
        return redirect(url_for('user_dashboard', search=search_query, category=category_filter))

    conn = get_db_connection()
    cursor = conn.cursor()

    # 3. Fetch Categories for the Navbar
    cursor.execute("SELECT DISTINCT category FROM products")
    categories = cursor.fetchall()

    # 4. Fetch specific product (SQLite uses ?)
    cursor.execute("SELECT * FROM products WHERE product_id = ?", (product_id,))
    product = cursor.fetchone()

    conn.close()

    # 5. Error handling
    if not product:
        flash("Product not found!", "danger")
        return redirect('/user-dashboard')

    # 6. Return template
    return render_template("user/product_details.html", 
                           product=product, 
                           categories=categories, 
                           user_name=session.get('user_name', 'User'))

# =================================================================
# DAY 11(0): SESSION-BASED CART LOGIC (FIXED ROUTES)
# =================================================================

# 1. VIEW THE CART
@app.route('/user/cart')
def view_cart():
    if 'user_id' not in session:
        return redirect('/user-login')

    # 1. Get Search and Category from the URL
    search_query = request.args.get('search', '')
    category_filter = request.args.get('category', '')

    # Redirect navbar search back to home/dashboard
    if search_query or (category_filter and category_filter != 'All Categories'):
        return redirect(url_for('user_dashboard', search=search_query, category=category_filter))

    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed

    # 2. Fetch Categories for the navbar dropdown
    cursor.execute("SELECT DISTINCT category FROM products")
    categories = cursor.fetchall()

    # 3. Calculate Grand Total for the Cart (Logic remains in session)
    cart = session.get('cart', {})
    grand_total = sum(item['price'] * item['quantity'] for item in cart.values())

    conn.close()

    # 4. Return template with user_name and categories for the navbar
    return render_template("user/cart.html", 
                           cart=cart, 
                           grand_total=grand_total, 
                           categories=categories, 
                           user_name=session.get('user_name'))

# --- QTY AND REMOVE ROUTES (Session-Based, no DB changes needed) ---

@app.route('/user/cart/increase/<pid>')
def increase_qty(pid):
    cart = session.get('cart', {})
    if pid in cart:
        cart[pid]['quantity'] += 1
        session['cart'] = cart
        session.modified = True
    return redirect('/user/cart')

@app.route('/user/cart/decrease/<pid>')
def decrease_qty(pid):
    cart = session.get('cart', {})
    if pid in cart:
        cart[pid]['quantity'] -= 1
        if cart[pid]['quantity'] <= 0:
            cart.pop(pid)
        session['cart'] = cart
        session.modified = True
    return redirect('/user/cart')

@app.route('/remove-from-cart/<string:pid>')
def remove_from_cart(pid):
    cart = session.get('cart', {})
    if pid in cart:
        cart.pop(pid)
        session['cart'] = cart
        session.modified = True
        flash("Item removed from cart.", "info")
    return redirect('/user/cart')

# =================================================================
# DAY 11: AJAX-BASED ADD TO CART (AMAZON STYLE)
# =================================================================
@app.route('/user/add-to-cart-ajax/<int:product_id>')
def add_to_cart_ajax(product_id):
    if 'user_id' not in session:
        return jsonify({"error": "not_logged_in"}), 401

    if 'cart' not in session:
        session['cart'] = {}

    cart = session['cart']
    pid = str(product_id)

    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed
    
    # SQLite: Changed %s to ?
    cursor.execute("SELECT name, price, image FROM products WHERE product_id=?", (product_id,))
    product = cursor.fetchone()
    conn.close()

    if not product:
        return jsonify({"error": "Product not found"}), 404

    if pid in cart:
        cart[pid]['quantity'] += 1
    else:
        # Using dict-style access because of conn.row_factory = sqlite3.Row
        cart[pid] = {
            'name': product['name'],
            'price': float(product['price']),
            'image': product['image'],
            'quantity': 1
        }

    session['cart'] = cart
    session.modified = True 

    # Calculate Total Items for the badge count
    total_items = sum(item['quantity'] for item in cart.values())

    return jsonify({
        "message": f"{product['name']} added to cart!",
        "cart_count": total_items
    })
# =================================================================
# DAY 12: RAZORPAY PAYMENT INTEGRATION (PART 1)
# =================================================================
import razorpay

# Initialize Razorpay Client (Keys from config.py)
razorpay_client = razorpay.Client(
    auth=(config.RAZORPAY_KEY_ID, config.RAZORPAY_KEY_SECRET)
)

@app.route('/user/pay')
def user_pay():
    # 1. Security Check
    if 'user_id' not in session:
        flash("Please login to checkout", "danger")
        return redirect('/user-login')

    # 2. Cart Check & Retrieval
    cart = session.get('cart', {})
    if not cart:
        flash("Your cart is empty!", "warning")
        return redirect('/user-dashboard')

    # --- SMARTCART NAVBAR LOGIC (SQLite Updated) ---
    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed
    
    # Fetch Categories for the dropdown and sub-navbar
    cursor.execute("SELECT DISTINCT category FROM products")
    categories = cursor.fetchall()
    
    # Get Username for the "Hello" message
    user_name = session.get('user_name', 'User')
    
    conn.close()
    # -----------------------------------------------

    # 3. Calculate Amount (Rupees to Paise)
    total_amount = sum(item['price'] * item['quantity'] for item in cart.values())
    amount_in_paise = int(total_amount * 100)

    try:
        # 4. Create Razorpay Order
        data = {
            "amount": amount_in_paise,
            "currency": "INR",
            "receipt": f"receipt_{random.randint(1000, 9999)}",
            "payment_capture": 1 
        }
        razorpay_order = razorpay_client.order.create(data=data)
        
        # 5. Store order ID in session
        session['razorpay_order_id'] = razorpay_order['id']

        # 6. Return template with ALL variables
        return render_template("user/payment.html", 
                               amount=total_amount, 
                               cart=cart,
                               key_id=config.RAZORPAY_KEY_ID, 
                               order_id=razorpay_order['id'],
                               categories=categories, 
                               user_name=user_name)
    
    except Exception as e:
        flash(f"Payment Gateway Error: {str(e)}", "danger")
        return redirect('/user/cart')

@app.route('/payment-success')
def payment_success():
    # 1. Session Check
    if 'user_id' not in session:
        return redirect('/user-login')

    # 2. Get IDs from the URL
    pid = request.args.get('payment_id')
    oid = request.args.get('order_id')
    
    # Navbar Search Sync
    search_query = request.args.get('search', '')
    category_filter = request.args.get('category', '')
    if search_query or (category_filter and category_filter != 'All Categories'):
        return redirect(url_for('user_dashboard', search=search_query, category=category_filter))

    # 3. Basic Security Check
    if not pid or not oid:
        flash("Payment failed or verification pending.", "danger")
        return redirect('/user/cart')

    # 4. Fetch Global Navbar Data (SQLite Updated)
    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed
    
    cursor.execute("SELECT DISTINCT category FROM products")
    categories = cursor.fetchall()
    
    conn.close()

    # 5. Clear Cart (Optional but Recommended)
    # After a successful payment, you typically want to empty the cart
    # session.pop('cart', None)

    # 6. Show Success Page
    return render_template("user/payment_success.html", 
                           payment_id=pid, 
                           order_id=oid,
                           categories=categories,
                           user_name=session.get('user_name', 'User'))


# =================================================================
# DAY 13: VERIFY PAYMENT & ATOMIC DATABASE STORAGE
# =================================================================
import traceback

@app.route('/verify-payment', methods=['POST'])
def verify_payment():
    if 'user_id' not in session:
        flash("Session expired. Please login again.", "danger")
        return redirect('/user-login')

    # 1. Get POST data from the hidden form
    razorpay_payment_id = request.form.get('razorpay_payment_id')
    razorpay_order_id = request.form.get('razorpay_order_id')
    razorpay_signature = request.form.get('razorpay_signature')

    # 2. Security Payload
    payload = {
        'razorpay_order_id': razorpay_order_id,
        'razorpay_payment_id': razorpay_payment_id,
        'razorpay_signature': razorpay_signature
    }

    try:
        # 3. Verify Signature
        razorpay_client.utility.verify_payment_signature(payload)
    except Exception as e:
        print(f"Signature Verification Failed: {e}")
        flash("Security Alert: Payment verification failed!", "danger")
        return redirect('/user/cart')

    # 4. Start Database Transaction
    user_id = session['user_id']
    cart = session.get('cart', {})
    
    if not cart:
        flash("Cart was empty. No order placed.", "warning")
        return redirect('/user/products')

    total_amount = sum(item['price'] * item['quantity'] for item in cart.values())

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # INSERT INTO orders (Header Info) - Swapped %s to ?
        cursor.execute("""
            INSERT INTO orders (user_id, razorpay_order_id, razorpay_payment_id, amount, payment_status)
            VALUES (?, ?, ?, ?, ?)
        """, (user_id, razorpay_order_id, razorpay_payment_id, total_amount, 'Paid'))
        
        # Get the ID of the order we just created
        order_db_id = cursor.lastrowid

        # INSERT INTO order_items (Detail Info) - Swapped %s to ?
        for pid_str, item in cart.items():
            cursor.execute("""
                INSERT INTO order_items (order_id, product_id, product_name, quantity, price)
                VALUES (?, ?, ?, ?, ?)
            """, (order_db_id, int(pid_str), item['name'], item['quantity'], item['price']))

        # 5. COMMIT
        conn.commit()
        
        # 6. Clear session data
        session.pop('cart', None)
        flash("Success! Your order has been placed.", "success")
        return redirect(f"/user/order-success/{order_db_id}")

    except Exception as e:
        # 7. ROLLBACK
        conn.rollback()
        print(f"Database Error: {e}")
        traceback.print_exc()
        flash("Order could not be saved. Please contact support.", "danger")
        return redirect('/user/cart')
    finally:
        conn.close()

# --- FIX: New Route to show the Success Receipt ---
@app.route('/user/order-success/<int:order_db_id>')
def order_success(order_db_id):
    if 'user_id' not in session:
        return redirect('/user-login')

    # 1. Navbar Search Sync
    search_query = request.args.get('search', '')
    category_filter = request.args.get('category', '')
    
    if search_query or (category_filter and category_filter != 'All Categories'):
        return redirect(url_for('user_dashboard', search=search_query, category=category_filter))

    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed

    # 2. Fetch Categories for the Navbar dropdown
    cursor.execute("SELECT DISTINCT category FROM products")
    categories = cursor.fetchall()

    # 3. Fetch main order (SQLite: Swapped %s for ?)
    cursor.execute("SELECT * FROM orders WHERE order_id=? AND user_id=?", 
                   (order_db_id, session['user_id']))
    order = cursor.fetchone()

    # 4. Fetch items for this order (SQLite: Swapped %s for ?)
    cursor.execute("SELECT * FROM order_items WHERE order_id=?", (order_db_id,))
    items = cursor.fetchall()

    conn.close()

    if not order:
        flash("Order not found.", "danger")
        return redirect('/user-dashboard')

    # 5. Return template with all required Navbar variables
    return render_template("user/order_success.html", 
                           order=order, 
                           items=items,
                           categories=categories,
                           user_name=session.get('user_name', 'User'))

# --- Route to view "My Orders" History List ---
@app.route('/user/my-orders')
def my_orders():
    if 'user_id' not in session: 
        return redirect('/user-login')

    # 1. Navbar Search Sync
    search_query = request.args.get('search', '')
    category_filter = request.args.get('category', '')
    
    if search_query or (category_filter and category_filter != 'All Categories'):
        return redirect(url_for('user_dashboard', search=search_query, category=category_filter))

    conn = get_db_connection()
    cursor = conn.cursor()

    # 2. Fetch Categories for Navbar
    cursor.execute("SELECT DISTINCT category FROM products")
    categories = cursor.fetchall()

    # 3. Fetch User Orders (SQLite: Swapped %s for ?)
    # SQLite supports standard SQL ordering by timestamp
    cursor.execute("SELECT * FROM orders WHERE user_id=? ORDER BY created_at DESC", 
                   (session['user_id'],))
    orders = cursor.fetchall()

    conn.close()

    # 4. Return template
    return render_template("user/my_orders.html", 
                           orders=orders, 
                           categories=categories, 
                           user_name=session.get('user_name', 'User'))

# -----------------------------------------------------------------
# DAY 14: GENERATE & DOWNLOAD INVOICE PDF
# -----------------------------------------------------------------
@app.route("/user/download-invoice/<int:order_id>")
def download_invoice(order_id):
    # Security: Ensure user is logged in
    if 'user_id' not in session:
        flash("Please login to download your invoice.", "danger")
        return redirect('/user-login')

    # 1. Fetch Order Data from SQLite
    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed
    
    # Secure check: ensure users can only download their own orders (SQLite uses ?)
    cursor.execute("SELECT * FROM orders WHERE order_id=? AND user_id=?", 
                   (order_id, session['user_id']))
    order = cursor.fetchone()

    # Fetch items for this order (SQLite uses ?)
    cursor.execute("SELECT * FROM order_items WHERE order_id=?", (order_id,))
    items = cursor.fetchall()
    
    conn.close()

    # 2. Safety Check
    if not order:
        flash("Invoice not found!", "danger")
        return redirect('/user/my-orders')

    # 3. Render the HTML Template
    html_content = render_template("user/invoice.html", 
                                   order=order, 
                                   items=items, 
                                   user_name=session.get('user_name', 'Customer'))

    # 4. Convert HTML String to PDF Bytes in Memory
    pdf_buffer = BytesIO()
    pisa_status = pisa.CreatePDF(html_content, dest=pdf_buffer)

    if pisa_status.err:
        return "Error generating PDF. Please try again later.", 500

    # 5. Create the Response for Download
    response = make_response(pdf_buffer.getvalue())
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'attachment; filename=Invoice_Order_{order_id}.pdf'

    return response

# ================================================================
# DAY 15: ADMIN ORDER MANAGEMENT
# ================================================================

@app.route('/admin/orders')
def admin_orders():
    if 'admin_id' not in session:
        return redirect('/admin-login')

    conn = get_db_connection()
    cursor = conn.cursor() # dictionary=True removed

    # SQLite supports JOINs just like MySQL
    cursor.execute("""
        SELECT o.*, u.name AS username 
        FROM orders o
        JOIN users u ON o.user_id = u.user_id
        ORDER BY o.created_at DESC
    """)
    all_orders = cursor.fetchall()
    
    conn.close()
    return render_template("admin/order_list.html", orders=all_orders)

@app.route('/admin/order/<int:order_id>')
def admin_order_details(order_id):
    if 'admin_id' not in session: 
        return redirect('/admin-login')

    conn = get_db_connection()
    cursor = conn.cursor()

    # Get Order info (SQLite uses ?)
    cursor.execute("SELECT * FROM orders WHERE order_id=?", (order_id,))
    order = cursor.fetchone()

    # Get Items inside that order (SQLite uses ?)
    cursor.execute("SELECT * FROM order_items WHERE order_id=?", (order_id,))
    items = cursor.fetchall()

    conn.close()
    return render_template("admin/order_details.html", order=order, items=items)

@app.route("/admin/update-order-status/<int:order_id>", methods=['POST'])
def update_order_status(order_id):
    if 'admin_id' not in session: 
        return redirect('/admin-login')

    new_status = request.form.get('status')
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # SQLite: Swapped %s for ?
    cursor.execute("UPDATE orders SET order_status=? WHERE order_id=?", (new_status, order_id))
    
    conn.commit()
    conn.close()

    flash(f"Order #{order_id} status updated to {new_status}!", "success")
    return redirect(f"/admin/order/{order_id}")






# ---------------- RUN APP -----------------------------
if __name__ == '__main__':
    app.run(debug=True)