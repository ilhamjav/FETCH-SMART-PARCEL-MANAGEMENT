from flask import Flask, render_template, request, jsonify, redirect, session,send_file
import sqlite3
import os
import io
import qrcode 
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "development-only-change-me")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, "parcels.db")


def get_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def create_database():
    conn = get_connection()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS parcels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            parcel_id TEXT UNIQUE,
            resident TEXT NOT NULL,
            apartment TEXT NOT NULL,
            courier TEXT NOT NULL,
            arrival TEXT NOT NULL,
            status TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL
        )
    """)


def create_database():
    conn = get_connection()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS parcels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            parcel_id TEXT UNIQUE,
            resident TEXT NOT NULL,
            apartment TEXT NOT NULL,
            courier TEXT NOT NULL,
            arrival TEXT NOT NULL,
            status TEXT NOT NULL,
            collection_date TEXT,
            collection_time TEXT
        )
    """)

    # Add new columns to existing databases safely
    columns = [
        row["name"]
        for row in conn.execute("PRAGMA table_info(parcels)").fetchall()
    ]

    if "collection_date" not in columns:
        conn.execute(
            "ALTER TABLE parcels ADD COLUMN collection_date TEXT"
        )

    if "collection_time" not in columns:
        conn.execute(
            "ALTER TABLE parcels ADD COLUMN collection_time TEXT"
        )

    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL
        )
    """)

    demo_users = []

    admin_password = os.environ.get("FETCH_ADMIN_PASSWORD")
    security_password = os.environ.get("FETCH_SECURITY_PASSWORD")

    if admin_password:
        demo_users.append(
            ("admin", generate_password_hash(admin_password), "Admin")
        )

    if security_password:
        demo_users.append(
            ("security", generate_password_hash(security_password), "Security")
        )

    for username, password, role in demo_users:
        existing = conn.execute(
            "SELECT id FROM users WHERE username = ?", (username,)
        ).fetchone()

        if not existing:
            conn.execute(
                "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
                (username, password, role)
            )

    count = conn.execute("SELECT COUNT(*) FROM parcels").fetchone()[0]

    if count == 0:
        samples = [
            ("FET-1001", "Aisha Khan", "A-102", "Amazon", "Today", "Pending"),
            ("FET-1002", "Rahul Kumar", "B-204", "Flipkart", "Today", "Collected"),
            ("FET-1003", "Sara Ali", "C-301", "Blue Dart", "Yesterday", "Pending")
        ]

        conn.executemany("""
            INSERT INTO parcels
            (parcel_id, resident, apartment, courier, arrival, status)
            VALUES (?, ?, ?, ?, ?, ?)
        """, samples)

    conn.commit()
    conn.close()



def login_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if "username" not in session:
            return redirect("/login")
        return function(*args, **kwargs)
    return wrapper


def api_login_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if "username" not in session:
            return jsonify({"error": "Please login first."}), 401
        return function(*args, **kwargs)
    return wrapper


def admin_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if "username" not in session:
            return jsonify({"error": "Please login first."}), 401
        if session.get("role") != "Admin":
            return jsonify({"error": "Admin access only."}), 403
        return function(*args, **kwargs)
    return wrapper


def parcel_to_dict(row):
    return {
        "id": row["parcel_id"],
        "resident": row["resident"],
        "apartment": row["apartment"],
        "courier": row["courier"],
        "date": row["arrival"],
        "status": row["status"],
        "collection_date": row["collection_date"],
        "collection_time": row["collection_time"]
    }


@app.route("/")
@login_required
def home():
    return render_template("index.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if "username" in session:
        return redirect("/")

    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        conn = get_connection()
        user = conn.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ).fetchone()
        conn.close()

        if user and check_password_hash(user["password"], password):
            session["username"] = user["username"]
            session["role"] = user["role"]
            return redirect("/")
        error = "Invalid username or password."

    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


@app.route("/api/parcels", methods=["GET"])
@api_login_required
def get_parcels():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM parcels ORDER BY id DESC").fetchall()
    conn.close()
    return jsonify([parcel_to_dict(row) for row in rows])


@app.route("/api/parcels", methods=["POST"])
@api_login_required
def add_parcel():
    data = request.get_json(silent=True) or {}

    resident = str(data.get("resident", "")).strip()
    apartment = str(data.get("apartment", "")).strip()
    courier = str(data.get("courier", "Other")).strip()
    collection_date = str(data.get("collection_date", "")).strip()
    collection_time = str(data.get("collection_time", "")).strip()

    if not resident or not apartment or not courier:
        return jsonify({"error": "Please fill in all parcel details."}), 400

    if not collection_date or not collection_time:
        return jsonify({"error": "Please select collection date and time."}), 400

    conn = get_connection()

    try:
        rows = conn.execute("SELECT parcel_id FROM parcels").fetchall()
        numbers = []

        for row in rows:
            try:
                numbers.append(int(row["parcel_id"].split("-")[-1]))
            except (ValueError, AttributeError):
                pass

        new_id = f"FET-{max(numbers, default=1000) + 1}"

        conn.execute("""
            INSERT INTO parcels
            (parcel_id, resident, apartment, courier, arrival, status,
             collection_date, collection_time)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            new_id,
            resident,
            apartment,
            courier,
            "Today",
            "Pending",
            collection_date,
            collection_time
        ))

        conn.commit()

        return jsonify({
            "message": "Parcel saved successfully.",
            "id": new_id
        }), 201

    except sqlite3.Error as error:
        conn.rollback()
        return jsonify({"error": str(error)}), 500

    finally:
        conn.close()

@app.route("/api/parcels/<parcel_id>/collection-details", methods=["PUT"])
@api_login_required
def update_collection_details(parcel_id):

    data = request.get_json(silent=True) or {}

    collection_date = str(data.get("collection_date", "")).strip()
    collection_time = str(data.get("collection_time", "")).strip()

    if not collection_date or not collection_time:
        return jsonify({"error": "Please enter both date and time."}), 400

    conn = get_connection()

    try:
        result = conn.execute("""
            UPDATE parcels
            SET collection_date = ?, collection_time = ?
            WHERE parcel_id = ?
        """, (collection_date, collection_time, parcel_id))

        if result.rowcount == 0:
            return jsonify({"error": "Parcel not found."}), 404

        conn.commit()

        return jsonify({"message": "Collection details updated successfully."})

    except sqlite3.Error as error:
        conn.rollback()
        return jsonify({"error": str(error)}), 500

    finally:
        conn.close()


@app.route("/api/parcels/<parcel_id>/qr", methods=["GET"])
@api_login_required
def generate_parcel_qr(parcel_id):

    conn = get_connection()
    parcel = conn.execute(
        "SELECT parcel_id FROM parcels WHERE parcel_id = ?",
        (parcel_id,)
    ).fetchone()
    conn.close()

    if parcel is None:
        return jsonify({"error": "Parcel not found."}), 404

    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4
    )

    qr.add_data(parcel_id)
    qr.make(fit=True)

    image = qr.make_image(
        fill_color="black",
        back_color="white"
    )

    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    buffer.seek(0)

    return send_file(
        buffer,
        mimetype="image/png",
        download_name=f"{parcel_id}.png"
    )

@app.route("/api/parcels/<parcel_id>", methods=["PATCH"])
@api_login_required
def update_parcel(parcel_id):
    data = request.get_json(silent=True) or {}
    status = data.get("status")
    if status not in ("Pending", "Collected"):
        return jsonify({"error": "Invalid parcel status."}), 400

    conn = get_connection()
    try:
        cursor = conn.execute(
            "UPDATE parcels SET status = ? WHERE parcel_id = ?",
            (status, parcel_id)
        )
        conn.commit()
        if cursor.rowcount == 0:
            return jsonify({"error": "Parcel not found."}), 404
        return jsonify({"message": "Parcel status saved successfully."})
    except sqlite3.Error as error:
        conn.rollback()
        return jsonify({"error": str(error)}), 500
    finally:
        conn.close()


# Admin-only: list user accounts
@app.route("/api/users", methods=["GET"])
@admin_required
def get_users():
    conn = get_connection()
    users = conn.execute(
        "SELECT id, username, role FROM users ORDER BY id"
    ).fetchall()
    conn.close()
    return jsonify([
        {"id": user["id"], "username": user["username"], "role": user["role"]}
        for user in users
    ])


# Admin-only: create a user account
@app.route("/api/users", methods=["POST"])
@admin_required
def add_user():
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))
    role = str(data.get("role", "")).strip()

    if not username or not password or role not in ("Admin", "Security"):
        return jsonify({"error": "Enter a username, password and valid role."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must contain at least 6 characters."}), 400

    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
            (username, generate_password_hash(password), role)
        )
        conn.commit()
        return jsonify({"message": "User account created successfully."}), 201
    except sqlite3.IntegrityError:
        return jsonify({"error": "That username already exists."}), 409
    finally:
        conn.close()


# Admin-only: delete a user account
@app.route("/api/users/<int:user_id>", methods=["DELETE"])
@admin_required
def delete_user(user_id):
    conn = get_connection()
    try:
        user = conn.execute(
            "SELECT id, username, role FROM users WHERE id = ?", (user_id,)
        ).fetchone()

        if not user:
            return jsonify({"error": "User not found."}), 404
        if user["username"] == session.get("username"):
            return jsonify({"error": "You cannot delete your own account while logged in."}), 400

        if user["role"] == "Admin":
            admin_count = conn.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'Admin'"
            ).fetchone()[0]
            if admin_count <= 1:
                return jsonify({"error": "At least one Admin account must remain."}), 400

        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
        return jsonify({"message": "User account deleted successfully."})
    finally:
        conn.close()

create_database()
if __name__ == "__main__":
    print("FETCH database location:", DATABASE)
    app.run(host="0.0.0.0", port=5000, debug=False)