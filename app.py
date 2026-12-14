import os
import sqlite3

from flask import (
    Flask, abort, flash, g, redirect, render_template,
    request, session, url_for
)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "unihub.db")

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-secret-key")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('student', 'teacher'))
);
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)
    db.commit()
    db.close()


@app.context_processor
def add_user_details():
    # These values can be used in every template.
    role = session.get("role", "")
    return {
        "name": session.get("name", "Guest"),
        "role": role,
        "is_logged_in": "user_id" in session,
        "is_teacher": role == "teacher"
    }


@app.route("/")
def home():
    return redirect(url_for("dashboard"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "student")

        if not name or not email or len(password) < 6:
            flash("Fill in all fields. Password needs at least 6 characters.", "error")
        elif role not in ("student", "teacher"):
            flash("Choose a valid role.", "error")
        else:
            db = get_db()
            try:
                db.execute(
                    "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
                    (name, email, generate_password_hash(password), role),
                )
                db.commit()
            except sqlite3.IntegrityError:
                flash("That email is already registered.", "error")
            else:
                flash("Account created. You can log in now.", "ok")
                return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT * FROM users WHERE email = ?", (email,)
        ).fetchone()

        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["role"] = user["role"]
            flash("Welcome back!", "ok")
            return redirect(url_for("dashboard"))

        flash("Email or password is incorrect.", "error")

    return render_template("login.html")


@app.route("/dashboard")
def dashboard():
    is_teacher = session.get("role") == "teacher"

    if is_teacher:
        cards = [
            {
                "title": "Review queue",
                "description": "Check projects submitted by students and approve, reject or ask for corrections.",
                "endpoint": "review_queue",
                "button_text": "Open review queue"
            },
            {
                "title": "Library",
                "description": "Browse all approved projects.",
                "endpoint": "library",
                "button_text": "Open library"
            }
        ]
        dashboard_title = "Teacher Dashboard"
    else:
        cards = [
            {
                "title": "Submit a project",
                "description": "Upload your project files for teacher review.",
                "endpoint": "submit_project",
                "button_text": "Submit project"
            },
            {
                "title": "My projects",
                "description": "Track the status of projects you have submitted.",
                "endpoint": "my_projects",
                "button_text": "View my projects"
            },
            {
                "title": "Library",
                "description": "Browse approved projects from other students.",
                "endpoint": "library",
                "button_text": "Open library"
            }
        ]
        dashboard_title = "Student Dashboard"

    return render_template(
        "dashboard.html",
        cards=cards,
        dashboard_title=dashboard_title,
        is_teacher=is_teacher
    )


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "ok")
    return redirect(url_for("login"))


# These pages are not built yet. The routes keep their links working
# with url_for() and return the same not-found result for now.
@app.route("/review")
def review_queue():
    abort(404)


@app.route("/library")
def library():
    abort(404)


@app.route("/submit")
def submit_project():
    abort(404)


@app.route("/projects")
def my_projects():
    abort(404)


init_db()

if __name__ == "__main__":
    app.run(debug=True)
