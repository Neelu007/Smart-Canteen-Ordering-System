from datetime import timedelta
import secrets
import os
from functools import wraps

from flask import (
    Flask, render_template, request,
    redirect, url_for, session, flash, jsonify
)

from werkzeug.security import generate_password_hash, check_password_hash

from database import (
    create_tables,
    insert_sample_food,
    get_connection
)


# ---------------------------------
# APPLICATION SETTINGS
# ---------------------------------

app = Flask(__name__)

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "smart-canteen-local-secret-key"
)

app.permanent_session_lifetime = timedelta(minutes=30)
app.config["SESSION_PERMANENT"] = True


# ---------------------------------
# SESSION STATUS
# ---------------------------------

@app.route("/session-status")
def session_status():
    if not session.get("role"):
        return jsonify({"active": False}), 401

    if not is_session_active():
        session.clear()
        return jsonify({"active": False}), 401

    session.permanent = True
    return jsonify({"active": True}), 200


# ---------------------------------
# SINGLE ACTIVE LOGIN SYSTEM
# ---------------------------------

def is_session_active():
    role = session.get("role")
    user_id = session.get("user_id")
    token = session.get("active_session_token")

    if not role or not user_id or not token:
        return False

    connection = get_connection()

    try:
        result = connection.execute("""
            SELECT session_token
            FROM active_sessions
            WHERE role = ? AND user_id = ?
        """, (role, user_id)).fetchone()

        return (
            result is not None
            and result["session_token"] == token
        )

    finally:
        connection.close()

# ---------------------------------
# HOME PAGE
# ---------------------------------

@app.route("/")
def home():
    return render_template("index.html")

# ---------------------------------
# REGISTER / LOGIN PAGE
# ---------------------------------

@app.route("/register-login")
def register_login():
    return render_template("login.html")

# ---------------------------------
# GUEST ONLY DECORATOR
# ---------------------------------

def guest_only(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if session.get("role"):
            return redirect(url_for("menu"))

        return function(*args, **kwargs)

    return wrapper


# ---------------------------------
# STUDENT REGISTRATION
# ---------------------------------

@app.route("/student/register", methods=["GET", "POST"])
@guest_only
def student_register():
    if request.method == "POST":
        # KEEP YOUR EXISTING REGISTRATION CODE HERE
        pass

    return render_template("student_register.html")

    name = request.form.get("full_name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    if not name or not email or not password:
            flash("Please fill in all fields.")
            return redirect(url_for("student_register"))

    if len(password) < 8:
            flash("Password must contain at least 8 characters.")
            return redirect(url_for("student_register"))

    password_hash = generate_password_hash(password)

    connection = get_connection()

    try:
            connection.execute("""
                INSERT INTO students
                (full_name, email, password_hash)
                VALUES (?, ?, ?)
            """, (name, email, password_hash))

            connection.commit()

            flash("Student registration successful! Please login.")
            return redirect(url_for("student_login"))

    except Exception as error:

            if "UNIQUE" in str(error).upper():
                flash("This email is already registered.")
            else:
                app.logger.exception("Student registration failed")
                flash("Registration failed. Please try again.")

    finally:
            connection.close()

    return render_template("student_register.html")


# ---------------------------------
# STUDENT LOGIN
# ---------------------------------

@app.route("/student/login", methods=["GET", "POST"])
@guest_only
def student_login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        connection = get_connection()
        try:
            student = connection.execute("""
                SELECT * FROM students
                WHERE LOWER(email) = ?
            """, (email,)).fetchone()
        finally:
            connection.close()

        if student and check_password_hash(student["password_hash"], password):
            session.clear()
            session.permanent = True
            session["user_id"] = student["id"]
            session["user_name"] = student["full_name"]
            session["role"] = "student"
            session["active_session_token"] = create_active_session(
                "student", student["id"]
            )
            flash("Welcome back, " + student["full_name"] + "!")
            return redirect(url_for("menu"))

        flash("Invalid student email or password.")

    return render_template("student_login.html")

# ---------------------------------
# STAFF REGISTRATION
# ---------------------------------


@app.route("/staff/register", methods=["GET", "POST"])
@guest_only
def staff_register():

    if request.method == "POST":

        name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        print("STAFF FORM DATA:", dict(request.form))

        if not name or not email or not password:
            flash(
        f"DEBUG: Name={bool(name)}, "
        f"Email={bool(email)}, "
        f"Password={bool(password)}, "
        f"Received fields={list(request.form.keys())}"
            )
            return redirect(url_for("staff_register"))



        if len(password) < 8:
            flash("Password must contain at least 8 characters.")
            return redirect(url_for("staff_register"))

        connection = get_connection()

        try:
            existing = connection.execute("""
                SELECT id FROM staff WHERE email = ?
            """, (email,)).fetchone()

            if existing:
                flash("Email already registered.")
                return redirect(url_for("staff_register"))

            staff_id = "STF" + secrets.token_hex(4).upper()
            registration_code = "REG" + secrets.token_hex(4).upper()

            password_hash = generate_password_hash(password)

            connection.execute("""
                INSERT INTO staff
                (full_name, staff_id, email, registration_code, password_hash)
                VALUES (?, ?, ?, ?, ?)
            """, (
                name,
                staff_id,
                email,
                registration_code,
                password_hash
            ))

            connection.commit()

            return render_template(
                "staff_credentials.html",
                staff_id=staff_id,
                registration_code=registration_code
            )

        except Exception:
            connection.rollback()
            app.logger.exception("Staff registration error")
            flash("Registration failed. Check the Flask terminal.")

        finally:
            connection.close()

    return render_template("staff_register.html")


# ---------------------------------
# STAFF LOGIN
# ---------------------------------

@app.route("/staff/login", methods=["GET", "POST"])
@guest_only
def staff_login():
    if request.method == "POST":
        login_id = request.form.get("login_id", "").strip()
        password = request.form.get("password", "")

        connection = get_connection()
        try:
            staff = connection.execute("""
                SELECT * FROM staff
                WHERE LOWER(email) = ?
                   OR UPPER(staff_id) = ?
                   OR UPPER(registration_code) = ?
            """, (
                login_id.lower(),
                login_id.upper(),
                login_id.upper()
            )).fetchone()
        finally:
            connection.close()

        if staff and check_password_hash(staff["password_hash"], password):
            session.clear()
            session.permanent = True
            session["user_id"] = staff["id"]
            session["user_name"] = staff["full_name"]
            session["role"] = "staff"
            session["active_session_token"] = create_active_session(
                "staff", staff["id"]
            )
            flash("Welcome, " + staff["full_name"] + "!")
            return redirect(url_for("staff_dashboard"))

        flash("Invalid login details or password.")

    return render_template("staff_login.html")

# ---------------------------------
# LOGOUT
# ---------------------------------

@app.route("/logout")
def logout():

    role = session.get("role")
    user_id = session.get("user_id")
    token = session.get("active_session_token")

    if role and user_id and token:

        connection = get_connection()

        try:
            connection.execute("""
                DELETE FROM active_sessions
                WHERE role = ?
                AND user_id = ?
                AND session_token = ?
            """, (role, user_id, token))

            connection.commit()

        finally:
            connection.close()

    session.clear()

    flash("You have been logged out successfully.")
    return redirect(url_for("home"))

# ---------------------------------
# FOOD MENU
# ---------------------------------

@app.route("/menu")
def menu():

    category = request.args.get("category", "").strip().title()

    categories = {
        "Snacks": ["samosa", "fries", "sandwich"],
        "Meals": ["idli", "dosa", "fried rice"],
        "Drinks": ["tea", "coffee"],
        "Desserts": ["cake"]
    }

    connection = get_connection()

    query = """
        SELECT id, name, description, price
        FROM menu_items
        WHERE available = 1
    """

    params = []

    if category in categories:
        conditions = []

        for keyword in categories[category]:
            conditions.append("LOWER(name) LIKE ?")
            params.append("%" + keyword + "%")

        query += " AND (" + " OR ".join(conditions) + ")"

    query += " ORDER BY id"

    food_items = connection.execute(query, params).fetchall()

    profile = None

    if session.get("role") == "student":
        profile = connection.execute("""
            SELECT full_name, email, id
            FROM students WHERE id = ?
        """, (session["user_id"],)).fetchone()

    elif session.get("role") == "staff":
        profile = connection.execute("""
            SELECT full_name, staff_id, id
            FROM staff WHERE id = ?
        """, (session["user_id"],)).fetchone()

    connection.close()

    return render_template(
        "menu.html",
        food_items=food_items,
        profile=profile,
        category=category
    )

# ---------------------------------
# STUDENT REQUIRED DECORATOR
# ---------------------------------

def student_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):

        if session.get("role") != "student":
            flash("Please login as a student first.", "warning")
            return redirect("/register-login")

        if not is_session_active():
            session.clear()
            flash("Your session has expired. Please login again.", "warning")
            return redirect("/register-login")

        return function(*args, **kwargs)

    return wrapper

# ---------------------------------
# ADD TO CART
# ---------------------------------

@app.route("/cart/add/<int:food_id>", methods=["POST"])
@student_required
def add_to_cart(food_id):

    connection = get_connection()

    food = connection.execute("""
        SELECT id FROM menu_items
        WHERE id = ? AND available = 1
    """, (food_id,)).fetchone()

    connection.close()

    if food is None:
        flash("Food item is unavailable.")
        return redirect(url_for("menu"))

    cart = session.get("cart", {})
    item_id = str(food_id)

    cart[item_id] = min(cart.get(item_id, 0) + 1, 99)

    session["cart"] = cart

    flash("Food added to cart successfully!")

    return redirect(url_for("cart"))


# ---------------------------------
# DISPLAY CART
# ---------------------------------

@app.route("/cart")
@student_required
def cart():

    cart_data = session.get("cart", {})
    cart_items = []
    total = 0

    connection = get_connection()

    for item_id, quantity in cart_data.items():

        food = connection.execute("""
            SELECT id, name, price
            FROM menu_items
            WHERE id = ? AND available = 1
        """, (item_id,)).fetchone()

        if food:

            subtotal = food["price"] * quantity

            cart_items.append({
                "id": food["id"],
                "name": food["name"],
                "price": food["price"],
                "quantity": quantity,
                "subtotal": subtotal
            })

            total += subtotal

    connection.close()

    return render_template(
        "cart.html",
        cart_items=cart_items,
        total=total
    )


# ---------------------------------
# UPDATE CART
# ---------------------------------

@app.route("/cart/update/<int:food_id>", methods=["POST"])
@student_required
def update_cart(food_id):

    try:
        quantity = int(request.form.get("quantity", 1))
    except (ValueError, TypeError):
        flash("Invalid quantity.")
        return redirect(url_for("cart"))

    cart = session.get("cart", {})
    item_id = str(food_id)

    if item_id in cart:

        if quantity <= 0:
            cart.pop(item_id)
        else:
            cart[item_id] = min(quantity, 99)

    session["cart"] = cart

    return redirect(url_for("cart"))


# ---------------------------------
# REMOVE FROM CART
# ---------------------------------

@app.route("/cart/remove/<int:food_id>", methods=["POST"])
@student_required
def remove_from_cart(food_id):

    cart = session.get("cart", {})
    cart.pop(str(food_id), None)

    session["cart"] = cart

    return redirect(url_for("cart"))


# ---------------------------------
# CHECKOUT
# ---------------------------------

@app.route("/checkout", methods=["GET", "POST"])
@student_required
def checkout():

    if request.method == "POST":
        return redirect(url_for("payment"))

    cart_data = session.get("cart", {})
    if not cart_data:
        flash("Your cart is empty!")
        return redirect(url_for("menu"))

    connection = get_connection()
    items = []
    total = 0

    try:
        for item_id, quantity in cart_data.items():
            food = connection.execute("""
                SELECT id, name, price
                FROM menu_items
                WHERE id = ? AND available = 1
            """, (item_id,)).fetchone()

            if food:
                subtotal = food["price"] * quantity

                items.append({
                    "id": food["id"],
                    "name": food["name"],
                    "price": food["price"],
                    "quantity": quantity,
                    "subtotal": subtotal
                })

                total += subtotal

    finally:
        connection.close()

    if not items:
        flash("No available food items in your cart.")
        return redirect(url_for("menu"))

    return render_template(
        "checkout.html",
        items=items,
        total=total
    )


# ---------------------------------
# DUMMY PAYMENT
# ---------------------------------

@app.route("/payment", methods=["GET", "POST"])
@student_required
def payment():

    cart_data = session.get("cart", {})

    if not cart_data:
        flash("Your cart is empty or already ordered.")
        return redirect(url_for("menu"))

    if request.method == "POST":

        payment_method = request.form.get("payment_method", "")

        allowed_methods = ["UPI", "Card", "Cash"]

        if payment_method not in allowed_methods:
            flash("Please select a valid payment method.")
            return redirect(url_for("payment"))

        connection = get_connection()

        try:
            # Lock database for a safe order transaction
            connection.execute("BEGIN IMMEDIATE")

            items = []
            total = 0

            # Recheck current food availability and prices
            for item_id, quantity in cart_data.items():

                food = connection.execute("""
                    SELECT id, name, price
                    FROM menu_items
                    WHERE id = ? AND available = 1
                """, (item_id,)).fetchone()

                if food:
                    items.append({
                        "id": food["id"],
                        "name": food["name"],
                        "price": food["price"],
                        "quantity": quantity
                    })

                    total += food["price"] * quantity

            if not items:
                raise ValueError("No available items in your cart.")

            # Generate a unique four-digit token
            token = None

            for attempt in range(10000):
                candidate = f"{secrets.randbelow(10000):04d}"

                existing = connection.execute("""
                    SELECT id FROM orders WHERE token = ?
                """, (candidate,)).fetchone()

                if existing is None:
                    token = candidate
                    break

            if token is None:
                raise ValueError(
                    "All four-digit tokens have been used."
                )

            # Demo payment: automatically simulated as successful
            cursor = connection.execute("""
                INSERT INTO orders
                (
                    student_id,
                    student_name,
                    total,
                    status,
                    token,
                    payment_method,
                    payment_status
                )
                VALUES (?, ?, ?, 'Pending', ?, ?, 'Success')
            """, (
                session["user_id"],
                session["user_name"],
                total,
                token,
                payment_method
            ))

            order_id = cursor.lastrowid

            # Save individual food items
            for item in items:
                connection.execute("""
                    INSERT INTO order_items
                    (order_id, food_id, food_name, quantity, price)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    order_id,
                    item["id"],
                    item["name"],
                    item["quantity"],
                    item["price"]
                ))

            connection.commit()
            print("ORDER SAVED SUCCESSFULLY")
            print("ORDER ID:", order_id)
            print("ORDER TOKEN:", token)

            # Clear cart only after successful database commit
            session["cart"] = {}
            print("REDIRECTING TO ORDER CONFIRMATION")

            return redirect(
                url_for("order_confirmation", order_id=order_id)
            )

        except Exception as error:
            connection.rollback()
            app.logger.exception("Payment/order creation failed")
            flash(str(error) if isinstance(error, ValueError)
                  else "Order failed. Please try again.")
            return redirect(url_for("payment"))

        finally:
            connection.close()

    # Display payment page
    connection = get_connection()
    items = []
    total = 0

    try:
        for item_id, quantity in cart_data.items():

            food = connection.execute("""
                SELECT id, name, price
                FROM menu_items
                WHERE id = ? AND available = 1
            """, (item_id,)).fetchone()

            if food:
                subtotal = food["price"] * quantity

                items.append({
                    "name": food["name"],
                    "quantity": quantity,
                    "subtotal": subtotal
                })

                total += subtotal

    finally:
        connection.close()

    if not items:
        flash("Your cart has no available items.")
        return redirect(url_for("menu"))

    return render_template(
        "payment.html",
        items=items,
        total=total
    )

# ---------------------------------
# ORDER CONFIRMATION
# ---------------------------------


@app.route("/order-confirmation/<int:order_id>")
@student_required
def order_confirmation(order_id):

    connection = get_connection()

    try:
        order = connection.execute("""
            SELECT *
            FROM orders
            WHERE id = ? AND student_id = ?
        """, (order_id, session["user_id"])).fetchone()

        if order is None:
            flash("Order not found.")
            return redirect(url_for("menu"))

        return render_template(
            "order_confirmation.html",
            order=order
        )

    finally:
        connection.close()


# ---------------------------------
# STUDENT PROFILE
# ---------------------------------

@app.route("/my-profile")
@student_required
def my_profile():

    connection = get_connection()

    try:
        # Get only the logged-in student's details
        student = connection.execute("""
            SELECT id, full_name, email, created_at
            FROM students
            WHERE id = ?
        """, (session["user_id"],)).fetchone()

        # Get only this student's orders
        orders = connection.execute("""
            SELECT
                orders.*,
                GROUP_CONCAT(
                    order_items.food_name || ' x' ||
                    order_items.quantity,
                    ', '
                ) AS items
            FROM orders
            LEFT JOIN order_items
                ON orders.id = order_items.order_id
            WHERE orders.student_id = ?
            GROUP BY orders.id
            ORDER BY orders.id DESC
        """, (session["user_id"],)).fetchall()

    finally:
        connection.close()

    if student is None:
        session.clear()
        flash("Student account not found. Please login again.")
        return redirect(url_for("student_login"))

    return render_template(
        "my_profile.html",
        student=student,
        orders=orders
    )

# ---------------------------------
# STAFF REQUIRED DECORATOR
# ---------------------------------

def staff_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):

        if session.get("role") != "staff":
            flash("Please login as staff first.", "warning")
            return redirect("/register-login")

        if not is_session_active():
            session.clear()
            flash("Your session has expired. Please login again.", "warning")
            return redirect("/register-login")

        return function(*args, **kwargs)

    return wrapper

# ---------------------------------
# STAFF DASHBOARD
#---------------------------------

@app.route("/staff/dashboard")
@staff_required
def staff_dashboard():
    #Your existing dashboard code

    connection = get_connection()

    food_items = connection.execute("""
        SELECT * FROM menu_items
        ORDER BY id DESC
    """).fetchall()

    orders = connection.execute("""
        SELECT
            orders.id,
            orders.token,
            orders.total,
            orders.status,
            orders.payment_method,
            orders.payment_status,
            orders.created_at,
            students.full_name,
            students.email,
            GROUP_CONCAT(
                order_items.food_name || ' x' ||
                order_items.quantity, ', '
            ) AS items
        FROM orders
        JOIN students ON orders.student_id = students.id
        LEFT JOIN order_items ON orders.id = order_items.order_id
        GROUP BY orders.id
        ORDER BY orders.id DESC
    """).fetchall()

    connection.close()

    return render_template(
        "staff_dashboard.html",
        food_items=food_items,
        orders=orders
    )


# ---------------------------------
# STAFF: ADD FOOD
# ---------------------------------

@app.route("/staff/menu/add", methods=["POST"])
@staff_required
def staff_add_food():

    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()

    try:
        price = float(request.form.get("price", 0))
    except ValueError:
        price = 0

    if not name or price <= 0:
        flash("Enter a valid food name and price.")
        return redirect(url_for("staff_dashboard"))

    connection = get_connection()

    connection.execute("""
        INSERT INTO menu_items
        (name, description, price, available)
        VALUES (?, ?, ?, 1)
    """, (name, description, price))

    connection.commit()
    connection.close()

    flash("Food item added successfully!")

    return redirect(url_for("staff_dashboard"))


# ---------------------------------
# STAFF: ENABLE/DISABLE FOOD
# ---------------------------------

@app.route("/staff/menu/toggle/<int:food_id>", methods=["POST"])
@staff_required
def staff_toggle_food(food_id):

    connection = get_connection()

    connection.execute("""
        UPDATE menu_items
        SET available = CASE
            WHEN available = 1 THEN 0
            ELSE 1
        END
        WHERE id = ?
    """, (food_id,))

    connection.commit()
    connection.close()

    flash("Food availability updated!")

    return redirect(url_for("staff_dashboard"))


# ---------------------------------
# STAFF: UPDATE ORDER STATUS
# ---------------------------------

@app.route("/staff/order/update/<int:order_id>", methods=["POST"])
@staff_required
def staff_update_order(order_id):

    status = request.form.get("status", "")

    allowed_statuses = [
        "Pending",
        "Preparing",
        "Ready",
        "Completed",
        "Cancelled"
    ]

    if status not in allowed_statuses:
        flash("Invalid order status.")
        return redirect(url_for("staff_dashboard"))

    connection = get_connection()

    connection.execute("""
        UPDATE orders
        SET status = ?
        WHERE id = ?
    """, (status, order_id))

    connection.commit()
    connection.close()

    flash("Order status updated!")

    return redirect(url_for("staff_dashboard"))

# ---------------------------------
# AUTOMATIC UPDATE APIs
# ---------------------------------

# Get latest food availability

@app.route("/api/menu-data")
def menu_data():

    category = request.args.get("category", "").strip().title()

    categories = {
        "Snacks": ["samosa", "fries", "sandwich"],
        "Meals": ["idli", "dosa", "fried rice"],
        "Drinks": ["tea", "coffee"],
        "Desserts": ["cake"]
    }

    connection = get_connection()

    query = """
        SELECT id, name, description, price, available
        FROM menu_items
        WHERE available = 1
    """

    params = []

    if category in categories:
        conditions = []

        for keyword in categories[category]:
            conditions.append("LOWER(name) LIKE ?")
            params.append("%" + keyword + "%")

        query += " AND (" + " OR ".join(conditions) + ")"

    query += " ORDER BY id"

    foods = connection.execute(query, params).fetchall()

    connection.close()

    return jsonify({
        "foods": [dict(food) for food in foods]
    })


# Get latest staff dashboard data
@app.route("/api/staff/dashboard-data")
@staff_required
def staff_dashboard_data():

    connection = get_connection()

    foods = connection.execute("""
        SELECT id, name, description, price, available
        FROM menu_items
        ORDER BY id DESC
    """).fetchall()

    orders = connection.execute("""
        SELECT
            orders.id,
            orders.total,
            orders.status,
            orders.created_at,
            students.full_name,
            students.email,
            GROUP_CONCAT(
                order_items.food_name || ' x' ||
                order_items.quantity, ', '
            ) AS items
        FROM orders
        JOIN students ON orders.student_id = students.id
        LEFT JOIN order_items
            ON orders.id = order_items.order_id
        GROUP BY orders.id
        ORDER BY orders.id DESC
    """).fetchall()

    connection.close()

    return jsonify({
        "foods": [dict(food) for food in foods],
        "orders": [dict(order) for order in orders]
    })


# Get latest orders for the logged-in student
@app.route("/api/my-orders-data")
@student_required
def my_orders_data():

    connection = get_connection()

    orders = connection.execute("""
        SELECT id, total, status, created_at
        FROM orders
        WHERE student_id = ?
        ORDER BY id DESC
    """, (session["user_id"],)).fetchall()

    connection.close()

    return jsonify({
        "orders": [dict(order) for order in orders]
    })

# ---------------------------------
# RUN APPLICATION - MUST BE LAST
# ---------------------------------

@app.route("/my-orders")
@student_required
def my_orders():
    connection = get_connection()

    try:
        orders = connection.execute("""
            SELECT
                orders.*,
                GROUP_CONCAT(
                    order_items.food_name || ' x' || order_items.quantity,
                    ', '
                ) AS items
            FROM orders
            LEFT JOIN order_items
                ON order_items.order_id = orders.id
            WHERE orders.student_id = ?
            GROUP BY orders.id
            ORDER BY orders.created_at DESC
        """, (session["user_id"],)).fetchall()

    finally:
        connection.close()

    return render_template("my_orders.html", orders=orders)

if __name__ == "__main__":
    app.run(
        debug=True,
        use_reloader=False,
        threaded=False
    )
