
import sqlite3
from pathlib import Path

DB_NAME = Path(__file__).resolve().parent / "canteen.db"


def get_connection():
    connection = sqlite3.connect(DB_NAME, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    return connection


def create_tables():
    connection = get_connection()

    try:
        connection.execute("PRAGMA journal_mode = WAL")

        connection.executescript("""
            CREATE TABLE IF NOT EXISTS menu_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                description TEXT,
                price REAL NOT NULL,
                available INTEGER DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS staff (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                staff_id TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                email TEXT,
                registration_code TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER,
                student_name TEXT NOT NULL DEFAULT '',
                total REAL NOT NULL,
                status TEXT DEFAULT 'Pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(student_id) REFERENCES students(id)
            );

            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                food_id INTEGER,
                food_name TEXT NOT NULL DEFAULT '',
                quantity INTEGER NOT NULL,
                price REAL NOT NULL,
                FOREIGN KEY(order_id) REFERENCES orders(id),
                FOREIGN KEY(food_id) REFERENCES menu_items(id)
                    ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS active_sessions (
                role TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                session_token TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (role, user_id)
            );
        """)

        # ---------------------------------
        # STAFF TABLE MIGRATION
        # ---------------------------------

        staff_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(staff)"
            ).fetchall()
        }

        staff_migrations = {
            "email": "TEXT",
            "registration_code": "TEXT"
        }

        for column, definition in staff_migrations.items():
            if column not in staff_columns:
                connection.execute(
                    f"ALTER TABLE staff ADD COLUMN {column} {definition}"
                )

        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_staff_email
            ON staff(email)
        """)

        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_staff_registration_code
            ON staff(registration_code)
        """)

        # ---------------------------------
        # ORDERS TABLE MIGRATION
        # ---------------------------------

        order_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(orders)"
            ).fetchall()
        }

        order_migrations = {
            "student_id": "INTEGER",
            "student_name": "TEXT NOT NULL DEFAULT ''",
            "token": "TEXT",
            "payment_method": "TEXT",
            "payment_status": "TEXT NOT NULL DEFAULT 'Pending'"
        }

        for column, definition in order_migrations.items():
            if column not in order_columns:
                connection.execute(
                    f"ALTER TABLE orders ADD COLUMN {column} {definition}"
                )

        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_unique_token
            ON orders(token)
        """)

        # ---------------------------------
        # ORDER ITEMS TABLE MIGRATION
        # ---------------------------------

        item_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(order_items)"
            ).fetchall()
        }

        item_migrations = {
            "order_id": "INTEGER",
            "food_id": "INTEGER",
            "food_name": "TEXT NOT NULL DEFAULT ''",
            "quantity": "INTEGER NOT NULL DEFAULT 1",
            "price": "REAL NOT NULL DEFAULT 0"
        }

        for column, definition in item_migrations.items():
            if column not in item_columns:
                connection.execute(
                    f"ALTER TABLE order_items ADD COLUMN {column} {definition}"
                )

        connection.commit()

        print("Database tables and migrations completed!")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def insert_sample_food():
    connection = get_connection()

    try:
        existing = connection.execute(
            "SELECT COUNT(*) FROM menu_items"
        ).fetchone()[0]

        if existing == 0:

            foods = [
                ("Veg Burger", "Fresh vegetable burger", 60),
                ("Pizza", "Cheese and vegetable pizza", 120),
                ("Sandwich", "Fresh vegetable sandwich", 50),
                ("Fried Rice", "Delicious vegetable fried rice", 90),
                ("Masala Dosa", "Crispy dosa with masala", 70),
                ("French Fries", "Crispy golden fries", 60)
            ]

            connection.executemany("""
                INSERT INTO menu_items
                (name, description, price, available)
                VALUES (?, ?, ?, 1)
            """, foods)

            connection.commit()

            print("Sample food items inserted!")

        else:
            print("Sample food items already exist.")

    finally:
        connection.close()
