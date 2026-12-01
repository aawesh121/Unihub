"""UniHub - University Projects Management System (Flask + SQLite).

Workflow: student uploads -> Pending -> teacher reviews -> Approved -> library.
"""
import functools
import os
import sqlite3
import uuid

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   send_from_directory, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")

# (key, label, allowed extensions, multiple files allowed)
KINDS = [
    ("zip", "Project ZIP", {".zip"}, False),
    ("logsheet", "Logsheet", {".pdf", ".doc", ".docx", ".xls", ".xlsx"}, False),
    ("report", "Report", {".pdf", ".doc", ".docx"}, False),
    ("screenshots", "Screenshots", {".png", ".jpg", ".jpeg", ".gif", ".webp"}, True),
    ("pptx", "Presentation (PPTX)", {".ppt", ".pptx"}, False),
]
STATUS_LABELS = {"pending": "Pending review", "approved": "Approved",
                 "rejected": "Rejected", "corrections": "Corrections requested"}
PREVIEWABLE = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp"}

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-change-me")
app.config["DATABASE"] = os.path.join(BASE_DIR, "unihub.db")
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024  # 100 MB per submission
# Teachers must enter this code when registering. Change it before deploying.
app.config["TEACHER_CODE"] = os.environ.get("TEACHER_CODE", "unihub-teacher")


# ---------- database ----------
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    with open(os.path.join(BASE_DIR, "schema.sql"), encoding="utf-8") as f:
        get_db().executescript(f.read())


@app.cli.command("init-db")
def init_db_command():
    """Create fresh tables (erases existing data)."""
    init_db()
    print("Database initialised.")


# ---------- auth ----------
@app.before_request
def load_user():
    uid = session.get("user_id")
    g.user = (get_db().execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
              if uid else None)


def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def teacher_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("login"))
        if g.user["role"] != "teacher":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        role = request.form.get("role", "student")
        error = None
        if not name or not email or len(password) < 6:
            error = "Fill in every field. Password needs at least 6 characters."
        elif role not in ("student", "teacher"):
            error = "Choose a valid role."
        elif role == "teacher" and request.form.get("teacher_code") != app.config["TEACHER_CODE"]:
            error = "Teacher code is incorrect."
        if error is None:
            try:
                get_db().execute(
                    "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
                    (name, email, generate_password_hash(password), role))
                get_db().commit()
                flash("Account created. Log in to continue.")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                error = "That email is already registered."
        flash(error)
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        user = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], request.form["password"]):
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("library"))
        flash("Email or password is incorrect.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------- helpers ----------
def get_project(project_id):
    project = get_db().execute(
        "SELECT p.*, u.name AS owner_name FROM projects p "
        "JOIN users u ON u.id = p.owner_id WHERE p.id = ?", (project_id,)).fetchone()
    if project is None:
        abort(404)
    return project


def can_view(project):
    """Approved projects are open to any logged-in user; otherwise owner or teacher."""
    return (project["status"] == "approved" or g.user["role"] == "teacher"
            or g.user["id"] == project["owner_id"])


def collect_uploads():
    """Validate uploaded files by type. Returns (uploads dict, error message)."""
    uploads = {}
    for key, label, exts, _multi in KINDS:
        valid = []
        for f in request.files.getlist(key):
            if not f or not f.filename:
                continue
            ext = os.path.splitext(f.filename)[1].lower()
            if ext not in exts:
                return None, f"{label}: {ext or 'that file'} is not allowed. Use {', '.join(sorted(exts))}."
            valid.append(f)
        uploads[key] = valid if _multi else valid[:1]
    return uploads, None


def store_uploads(project_id, uploads):
    """Save files to disk; a new upload of a kind replaces the old one."""
    db = get_db()
    for kind, files in uploads.items():
        if not files:
            continue
        for old in db.execute("SELECT * FROM files WHERE project_id = ? AND kind = ?",
                              (project_id, kind)).fetchall():
            path = os.path.join(UPLOAD_DIR, old["stored_name"])
            if os.path.exists(path):
                os.remove(path)
        db.execute("DELETE FROM files WHERE project_id = ? AND kind = ?", (project_id, kind))
        for f in files:
            ext = os.path.splitext(f.filename)[1].lower()
            stored = uuid.uuid4().hex + ext
            f.save(os.path.join(UPLOAD_DIR, stored))
            db.execute("INSERT INTO files (project_id, kind, original_name, stored_name) "
                       "VALUES (?, ?, ?, ?)", (project_id, kind, f.filename, stored))
    db.commit()


# ---------- library (approved projects) ----------
@app.route("/")
@login_required
def library():
    q = request.args.get("q", "").strip()
    sql = ("SELECT p.*, u.name AS owner_name FROM projects p "
           "JOIN users u ON u.id = p.owner_id WHERE p.status = 'approved'")
    params = []
    if q:
        sql += " AND (p.title LIKE ? OR p.course LIKE ? OR u.name LIKE ?)"
        params = [f"%{q}%"] * 3
    projects = get_db().execute(sql + " ORDER BY p.reviewed_at DESC", params).fetchall()
    return render_template("library.html", projects=projects, q=q)


# ---------- student: submit and track ----------
@app.route("/submit", methods=["GET", "POST"])
@login_required
def submit():
    if g.user["role"] != "student":
        abort(403)
    if request.method == "POST":
        title = request.form["title"].strip()
        uploads, error = collect_uploads()
        if not title:
            error = "A project needs a title."
        elif error is None:
            missing = [label for key, label, _e, _m in KINDS if not uploads[key]]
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
            store_uploads(cur.lastrowid, uploads)
            flash("Submitted. Your project is pending teacher review.")
            return redirect(url_for("project_detail", project_id=cur.lastrowid))
    return render_template("submit.html", project=None, kinds=KINDS)


@app.route("/my-projects")
@login_required
def my_projects():
    projects = get_db().execute(
        "SELECT * FROM projects WHERE owner_id = ? ORDER BY created_at DESC",
        (g.user["id"],)).fetchall()
    return render_template("my_projects.html", projects=projects, labels=STATUS_LABELS)


@app.route("/project/<int:project_id>/resubmit", methods=["GET", "POST"])
@login_required
def resubmit(project_id):
    project = get_project(project_id)
    if g.user["id"] != project["owner_id"]:
        abort(403)
    if project["status"] != "corrections":
        flash("Only projects with requested corrections can be resubmitted.")
        return redirect(url_for("project_detail", project_id=project_id))
    if request.method == "POST":
        title = request.form["title"].strip()
        uploads, error = collect_uploads()
        if not title:
            error = "A project needs a title."
        if error:
            flash(error)
        else:
            get_db().execute(
                "UPDATE projects SET title=?, course=?, description=?, status='pending' WHERE id=?",
                (title, request.form["course"].strip(), request.form["description"].strip(),
                 project_id))
            get_db().commit()
            store_uploads(project_id, uploads)
            flash("Resubmitted. Your project is pending review again.")
            return redirect(url_for("project_detail", project_id=project_id))
    return render_template("submit.html", project=project, kinds=KINDS)


# ---------- project page and files ----------
@app.route("/project/<int:project_id>")
@login_required
def project_detail(project_id):
    project = get_project(project_id)
    if not can_view(project):
        abort(403)
    files = get_db().execute("SELECT * FROM files WHERE project_id = ? ORDER BY id",
                             (project_id,)).fetchall()
    grouped = {key: [f for f in files if f["kind"] == key] for key, *_ in KINDS}
    return render_template("project_detail.html", project=project, grouped=grouped,
                           kinds=KINDS, labels=STATUS_LABELS, previewable=PREVIEWABLE)


def serve_file(file_id, as_attachment):
    row = get_db().execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
    if row is None:
        abort(404)
    if not can_view(get_project(row["project_id"])):
        abort(403)
    ext = os.path.splitext(row["stored_name"])[1].lower()
    if not as_attachment and ext not in PREVIEWABLE:
        as_attachment = True  # no browser preview for ZIP, Office files
    return send_from_directory(UPLOAD_DIR, row["stored_name"], as_attachment=as_attachment,
                               download_name=row["original_name"])


@app.route("/file/<int:file_id>/download")
@login_required
def file_download(file_id):
    return serve_file(file_id, True)


@app.route("/file/<int:file_id>/preview")
@login_required
def file_preview(file_id):
    return serve_file(file_id, False)


# ---------- teacher: review ----------
@app.route("/review")
@teacher_required
def review_queue():
    projects = get_db().execute(
        "SELECT p.*, u.name AS owner_name FROM projects p JOIN users u ON u.id = p.owner_id "
        "WHERE p.status = 'pending' ORDER BY p.created_at").fetchall()
    return render_template("review_queue.html", projects=projects)


@app.route("/project/<int:project_id>/review", methods=["POST"])
@teacher_required
def review(project_id):
    project = get_project(project_id)
    action = request.form["action"]
    comment = request.form.get("comment", "").strip()
    outcomes = {"approve": "approved", "reject": "rejected", "corrections": "corrections"}
    if project["status"] != "pending" or action not in outcomes:
        abort(400)
    if action in ("reject", "corrections") and not comment:
        flash("Add a comment so the student knows why.")
        return redirect(url_for("project_detail", project_id=project_id))
    get_db().execute(
        "UPDATE projects SET status=?, teacher_comment=?, reviewed_by=?, "
        "reviewed_at=CURRENT_TIMESTAMP WHERE id=?",
        (outcomes[action], comment, g.user["id"], project_id))
    get_db().commit()
    flash(f"Project marked as {STATUS_LABELS[outcomes[action]].lower()}.")
    return redirect(url_for("review_queue"))


if __name__ == "__main__":
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    if not os.path.exists(app.config["DATABASE"]):
        with app.app_context():
            init_db()
    app.run(debug=True)
