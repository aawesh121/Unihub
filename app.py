from flask import Flask, render_template, session, redirect

app = Flask(__name__)
app.secret_key = "dev-key"

@app.route("/")
def home():
    return render_template("base.html")

@app.route("/as/<role>")
def fake_login(role):
    session["user_id"] = 1
    session["role"] = role
    session["name"] = "Test " + role.title()
    return redirect("/")

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

if __name__ == "__main__":
    app.run(debug=True)

    import os
import sqlite3

from flask import Flask, flash, g, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "unihub.db")

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-secret-key")
TEACHER_CODE = os.environ.get("TEACHER_CODE", "TEACHER2026")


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
    with open(os.path.join(BASE_DIR, "schema.sql")) as f:
        db.executescript(f.read())
    db.commit()
    db.close()


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "student")
        code = request.form.get("teacher_code", "").strip()

        if not name or not email or len(password) < 6:
            flash("Fill in all fields. Password needs at least 6 characters.", "error")
        elif role not in ("student", "teacher"):
            flash("Choose a valid role.", "error")
        elif role == "teacher" and code != TEACHER_CODE:
            flash("Wrong teacher code.", "error")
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
                return redirect(url_for("register"))  # change to "login" once you add a login route
    return render_template("register.html")


init_db()

if __name__ == "__main__":
    app.run(debug=True)