import os
import uuid
from flask import Flask, render_template, request, url_for, redirect, flash
from PIL import Image
from db import get_db_connection
from dotenv import load_dotenv
from flask import session
from werkzeug.security import check_password_hash
from werkzeug.utils import secure_filename
from flask_wtf.csrf import CSRFProtect

load_dotenv()

app = Flask(__name__)

# Image upload configuration
app.config["UPLOAD_FOLDER"] = os.path.join(
    app.root_path, "static", "uploads", "stations"
)

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}

def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )

def is_valid_image(file):
    try:
        image = Image.open(file)
        print("Detected image format:", image.format)

        image.verify()
        file.seek(0)

        return True

    except Exception as e:
        print("Image validation error:", e)
        file.seek(0)

        return False

app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

app.secret_key = os.environ.get("FLASH_KEY")

csrf = CSRFProtect(app)

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = False

@app.route("/")
def home():
    connection = None
    cursor = None
    search_station = request.args.get("search_station","").strip()
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        if search_station:
            query = """
            SELECT * FROM stations
            WHERE status = %s
            AND station_name LIKE %s
            """
            values = ("Approved", f"%{search_station}%")
            cursor.execute(query, values)
            results = cursor.fetchall()
            return render_template("index.html", results=results)
        else:
            query = "SELECT * FROM stations WHERE status='Approved'"    
            cursor.execute(query)
            results = cursor.fetchall()
            return render_template("index.html", results=results)
    except Exception as e:
        print("Database Error", e)
        return "Something went wrong. Please try again later.", 500
    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()


@app.route("/submit", methods=["POST"])
def submit_station():
    station_name = request.form.get("station_name", "").strip()
    area = request.form.get("area", "").strip()
    connector_type = request.form.get("connector_type", "").strip()
    latitude = request.form.get("latitude", "").strip()
    longitude = request.form.get("longitude", "").strip()

    # Validate coordinates
    try:
        latitude = float(latitude)
        longitude = float(longitude)

        if not -90 <= latitude <= 90:
            return render_template("result.html", error="Invalid latitude!")

        if not -180 <= longitude <= 180:
            return render_template("result.html", error="Invalid longitude!")

    except ValueError:
        return render_template("result.html", error="Please enter valid coordinates!")

    # Get uploaded images
    station_file = request.files.get("station_photo")
    charger_file = request.files.get("charger_photo")

    # Validate text fields
    if not station_name:
        return render_template("result.html", error="Enter station name!")

    elif not area:
        return render_template("result.html", error="Enter area name!")

    elif not connector_type:
        return render_template("result.html", error="Enter connector name!")

    # Station photo is required
    if not station_file or not station_file.filename:
        return render_template("result.html", error="Upload station photo!")

    # Validate station photo
    if not allowed_file(station_file.filename):
        return render_template("result.html", error="Invalid station photo format!")

    if not is_valid_image(station_file):
        print("Station image validation failed")
        return render_template("result.html", error="Invalid station image!")

    # Validate optional charger photo
    if charger_file and charger_file.filename:
        if not allowed_file(charger_file.filename):
            return render_template("result.html", error="Invalid charger photo format!")

        if not is_valid_image(charger_file):
            return render_template("result.html", error="Invalid charger image!")

    connection = None
    cursor = None
    saved_files = []

    try:
        # Generate unique filenames
        station_filename = (
            uuid.uuid4().hex
            + os.path.splitext(secure_filename(station_file.filename))[1].lower()
        )

        station_path = os.path.join(
            app.config["UPLOAD_FOLDER"], station_filename
        )

        # Save station photo
        station_file.save(station_path)
        saved_files.append(station_path)

        charger_filename = None

        # Save charger photo only if provided
        if charger_file and charger_file.filename:
            charger_filename = (
                uuid.uuid4().hex
                + os.path.splitext(secure_filename(charger_file.filename))[1].lower()
            )

            charger_path = os.path.join(
                app.config["UPLOAD_FOLDER"], charger_filename
            )

            charger_file.save(charger_path)
            saved_files.append(charger_path)

        # Store image paths in database
        station_photo = "uploads/stations/" + station_filename

        charger_photo = None
        if charger_filename:
            charger_photo = "uploads/stations/" + charger_filename

        connection = get_db_connection()
        cursor = connection.cursor()

        query = """
        INSERT INTO stations
        (station_name, area, connector_type, latitude, longitude, station_photo, charger_photo)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """

        values = (
            station_name,
            area,
            connector_type,
            latitude,
            longitude,
            station_photo,
            charger_photo
        )

        cursor.execute(query, values)
        connection.commit()

        flash("Station submitted successfully!", "success")
        return redirect(url_for("home"))

    except Exception as e:
        print("Submission Error:", e)

        # Remove uploaded files if submission fails
        for file_path in saved_files:
            if os.path.exists(file_path):
                os.remove(file_path)

        return "Something went wrong. Please try again later.", 500

    finally:
        if cursor:
            cursor.close()

        if connection:
            connection.close()


@app.route("/login", methods=["GET","POST"])
def login():

    if request.method == "GET":
        return render_template("login.html")

    elif request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")

        admin_username = os.environ.get("ADMIN_USERNAME")
        admin_password = os.environ.get("ADMIN_PASSWORD_HASH")

        if username == admin_username and check_password_hash(admin_password,password):
            session["admin_logged_in"] = True
            return redirect(url_for("admin"))
        else:
            flash("Invalid username or password!", "error")
            return render_template("login.html")

@app.route("/logout", methods=["POST"])
def logout():
    session.pop("admin_logged_in", None)
    return redirect(url_for("login"))

@app.route("/admin")
def admin():
    connection = None
    cursor = None
    try:
        if not session.get("admin_logged_in"):
            return redirect(url_for("login"))
        else:
            connection = get_db_connection()
            cursor = connection.cursor()
            cursor.execute("SELECT * FROM stations")
            results = cursor.fetchall()
            return render_template("admin.html", results=results)
    except Exception as e:
        return "Something went wrong, Please try again later.", 500
    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()

@app.route("/reject", methods=["POST"])
def reject_station():
    connection = None
    cursor = None
    try:
        if not session.get("admin_logged_in"):
            return redirect(url_for("login"))
        else:
            connection = get_db_connection()
            cursor = connection.cursor()
            station_id = request.form.get("station_id")
            query="""
            UPDATE stations 
            SET status = %s
            WHERE station_id = %s
            """
            values = ("Rejected", station_id)
            cursor.execute(query,values)
            connection.commit()
            flash("Station rejected successfully!", "success")
            return redirect(url_for("admin"))
    except Exception as e:
        return "Something went wrong, Please try again later.", 500
    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()

@app.route("/approve", methods=["POST"])
def approve_station():
    connection = None
    cursor = None
    try:
        if not session.get("admin_logged_in"):
            return redirect(url_for("login"))
        else:
            connection = get_db_connection()
            cursor = connection.cursor()
            station_id = request.form.get("station_id")
            query="""
            UPDATE stations 
            SET status = %s
            WHERE station_id = %s
            """
            values = ("Approved", station_id)
            cursor.execute(query,values)
            connection.commit()
            flash("Station approved successfully!", "success")
            return redirect(url_for("admin"))
    except Exception as e:
        return "Something went wrong, Please try again later.", 500
    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()

if __name__ == "__main__":
    app.run(debug=True)