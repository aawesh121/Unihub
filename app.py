import os
import sqlite3
import uuid

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   send_from_directory, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")

# key, label, allowed extensions, can upload many files
KINDS = [
    ("zip", "Project ZIP", [".zip"], False),
    ("logsheet", "Logsheet", [".pdf", ".doc", ".docx", ".xls", ".xlsx"], False),
    ("report", "Report", [".pdf", ".doc", ".docx"], False),
    ("screenshots", "Screenshots", [".png", ".jpg", ".jpeg", ".gif", ".webp"], True),
    ("pptx", "Presentation (PPTX)", [".ppt", ".pptx"], False),
]
STATUS_LABELS = {
    "pending": "Pending review",
    "approved": "Approved",
    "rejected": "Rejected",
    "corrections": "Corrections requested",
}
PREVIEWABLE = [".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp"]

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-change-me")
app.config["DATABASE"] = os.path.join(BASE_DIR, "unihub.db")
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024  # 100 MB
app.config["TEACHER_CODE"] = os.environ.get("TEACHER_CODE", "unihub-teacher")


# ---------- database ----------
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    with open(os.path.join(BASE_DIR, "schema.sql"), encoding="utf-8") as f:
        get_db().executescript(f.read())


@app.cli.command("init-db")
def init_db_command():
    init_db()
    print("Database initialised.")


# ---------- login ----------
@app.before_request
def load_user():
    g.user = None
    user_id = session.get("user_id")
    if user_id:
        g.user = get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        role = request.form.get("role", "student")

        if name == "" or email == "" or len(password) < 6:
            flash("Fill in every field. Password needs at least 6 characters.")
        elif role not in ("student", "teacher"):
            flash("Choose a valid role.")
        elif role == "teacher" and request.form.get("teacher_code") != app.config["TEACHER_CODE"]:
            flash("Teacher code is incorrect.")
        else:
            try:
                get_db().execute(
                    "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
                    (name, email, generate_password_hash(password), role))
                get_db().commit()
                flash("Account created. Log in to continue.")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("That email is already registered.")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        user = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("library"))
        flash("Email or password is incorrect.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------- helper functions ----------
def get_project(project_id):
    project = get_db().execute(
        "SELECT p.*, u.name AS owner_name FROM projects p "
        "JOIN users u ON u.id = p.owner_id WHERE p.id = ?", (project_id,)).fetchone()
    if project is None:
        abort(404)
    return project


def can_view(project):
    # approved projects are public to logged-in users, others only owner and teachers
    if project["status"] == "approved":
        return True
    if g.user["role"] == "teacher":
        return True
    return g.user["id"] == project["owner_id"]


def get_extension(filename):
    return os.path.splitext(filename)[1].lower()


def collect_uploads():
    # checks the file types, returns (files, error)
    uploads = {}
    for key, label, extensions, multiple in KINDS:
        files = []
        for f in request.files.getlist(key):
            if f.filename == "":
                continue
            ext = get_extension(f.filename)
            if ext not in extensions:
                return None, label + ": " + (ext or "that file") + " is not allowed."
            files.append(f)
        if not multiple:
            files = files[:1]
        uploads[key] = files
    return uploads, None


def store_uploads(project_id, uploads):
    db = get_db()
    for kind in uploads:
        files = uploads[kind]
        if len(files) == 0:
            continue

        # a new upload replaces the old files of that kind
        old_files = db.execute("SELECT * FROM files WHERE project_id = ? AND kind = ?",
                               (project_id, kind)).fetchall()
        for old in old_files:
            path = os.path.join(UPLOAD_DIR, old["stored_name"])
            if os.path.exists(path):
                os.remove(path)
        db.execute("DELETE FROM files WHERE project_id = ? AND kind = ?", (project_id, kind))

        for f in files:
            stored_name = uuid.uuid4().hex + get_extension(f.filename)
            f.save(os.path.join(UPLOAD_DIR, stored_name))
            db.execute(
                "INSERT INTO files (project_id, kind, original_name, stored_name) "
                "VALUES (?, ?, ?, ?)", (project_id, kind, f.filename, stored_name))
    db.commit()


# ---------- library ----------
@app.route("/")
def library():
    if g.user is None:
        return redirect(url_for("login"))

    q = request.args.get("q", "").strip()
    sql = ("SELECT p.*, u.name AS owner_name FROM projects p "
           "JOIN users u ON u.id = p.owner_id WHERE p.status = 'approved'")
    params = []
    if q:
        sql += " AND (p.title LIKE ? OR p.course LIKE ? OR u.name LIKE ?)"
        params = ["%" + q + "%", "%" + q + "%", "%" + q + "%"]
    sql += " ORDER BY p.reviewed_at DESC"

    projects = get_db().execute(sql, params).fetchall()
    return render_template("library.html", projects=projects, q=q)


# ---------- student pages ----------
@app.route("/submit", methods=["GET", "POST"])
def submit():
    if g.user is None:
        return redirect(url_for("login"))
    if g.user["role"] != "student":
        abort(403)

    if request.method == "POST":
        title = request.form["title"].strip()
        uploads, error = collect_uploads()

        if title == "":
            error = "A project needs a title."
        elif error is None:
            missing = []
            for key, label, extensions, multiple in KINDS:
                if len(uploads[key]) == 0:
                    missing.append(label)
            if missing:
                error = "Upload every item. Missing: " + ", ".join(missing) + "."

        if error:
            flash(error)
        else:
            cur = get_db().execute(
                "INSERT INTO projects (owner_id, title, course, description) VALUES (?, ?, ?, ?)",
                (g.user["id"], title, request.form["course"].strip(),
                 request.form["description"].strip()))
            get_db().commit()
            project_id = cur.lastrowid
            store_uploads(project_id, uploads)
            flash("Submitted. Your project is pending teacher review.")
            return redirect(url_for("project_detail", project_id=project_id))

    return render_template("submit.html", project=None, kinds=KINDS)


@app.route("/my-projects")
def my_projects():
    if g.user is None:
        return redirect(url_for("login"))
    projects = get_db().execute(
        "SELECT * FROM projects WHERE owner_id = ? ORDER BY created_at DESC",
        (g.user["id"],)).fetchall()
    return render_template("project_list.html", projects=projects, labels=STATUS_LABELS,
                           title="My projects", show_owner=False,
                           empty_text="You have not submitted anything yet.")


@app.route("/project/<int:project_id>/resubmit", methods=["GET", "POST"])
def resubmit(project_id):
    if g.user is None:
        return redirect(url_for("login"))
    project = get_project(project_id)
    if g.user["id"] != project["owner_id"]:
        abort(403)
    if project["status"] != "corrections":
        flash("Only projects with requested corrections can be resubmitted.")
        return redirect(url_for("project_detail", project_id=project_id))

    if request.method == "POST":
        title = request.form["title"].strip()
        uploads, error = collect_uploads()
        if title == "":
            error = "A project needs a title."

        if error:
            flash(error)
        else:
            get_db().execute(
                "UPDATE projects SET title = ?, course = ?, description = ?, status = 'pending' "
                "WHERE id = ?",
                (title, request.form["course"].strip(), request.form["description"].strip(),
                 project_id))
            get_db().commit()
            store_uploads(project_id, uploads)
            flash("Resubmitted. Your project is pending review again.")
            return redirect(url_for("project_detail", project_id=project_id))

    return render_template("submit.html", project=project, kinds=KINDS)


# ---------- project page and files ----------
@app.route("/project/<int:project_id>")
def project_detail(project_id):
    if g.user is None:
        return redirect(url_for("login"))
    project = get_project(project_id)
    if not can_view(project):
        abort(403)

    files = get_db().execute("SELECT * FROM files WHERE project_id = ? ORDER BY id",
                             (project_id,)).fetchall()
    grouped = {}
    for key, label, extensions, multiple in KINDS:
        grouped[key] = []
    for f in files:
        grouped[f["kind"]].append(f)

    return render_template("project_detail.html", project=project, grouped=grouped,
                           kinds=KINDS, labels=STATUS_LABELS, previewable=PREVIEWABLE)


def send_project_file(file_id, as_attachment):
    row = get_db().execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
    if row is None:
        abort(404)
    if not can_view(get_project(row["project_id"])):
        abort(403)

    # zip and office files cannot be previewed in the browser
    if get_extension(row["stored_name"]) not in PREVIEWABLE:
        as_attachment = True
    return send_from_directory(UPLOAD_DIR, row["stored_name"], as_attachment=as_attachment,
                               download_name=row["original_name"])


@app.route("/file/<int:file_id>/download")
def file_download(file_id):
    if g.user is None:
        return redirect(url_for("login"))
    return send_project_file(file_id, True)


@app.route("/file/<int:file_id>/preview")
def file_preview(file_id):
    if g.user is None:
        return redirect(url_for("login"))
    return send_project_file(file_id, False)


# ---------- teacher pages ----------
@app.route("/review")
def review_queue():
    if g.user is None:
        return redirect(url_for("login"))
    if g.user["role"] != "teacher":
        abort(403)
    projects = get_db().execute(
        "SELECT p.*, u.name AS owner_name FROM projects p JOIN users u ON u.id = p.owner_id "
        "WHERE p.status = 'pending' ORDER BY p.created_at").fetchall()
    return render_template("project_list.html", projects=projects, labels=STATUS_LABELS,
                           title="Review queue", show_owner=True,
                           empty_text="Nothing is waiting for review.")


@app.route("/project/<int:project_id>/review", methods=["POST"])
def review(project_id):
    if g.user is None:
        return redirect(url_for("login"))
    if g.user["role"] != "teacher":
        abort(403)

    project = get_project(project_id)
    action = request.form["action"]
    comment = request.form.get("comment", "").strip()
    new_status = {"approve": "approved", "reject": "rejected", "corrections": "corrections"}

    if project["status"] != "pending" or action not in new_status:
        abort(400)
    if action in ("reject", "corrections") and comment == "":
        flash("Add a comment so the student knows why.")
        return redirect(url_for("project_detail", project_id=project_id))

    status = new_status[action]
    get_db().execute(
        "UPDATE projects SET status = ?, teacher_comment = ?, reviewed_by = ?, "
        "reviewed_at = CURRENT_TIMESTAMP WHERE id = ?",
        (status, comment, g.user["id"], project_id))
    get_db().commit()
    flash("Project marked as " + STATUS_LABELS[status].lower() + ".")
    return redirect(url_for("review_queue"))


if __name__ == "__main__":
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    if not os.path.exists(app.config["DATABASE"]):
        with app.app_context():
            init_db()
    app.run(debug=True)

# my first git commit