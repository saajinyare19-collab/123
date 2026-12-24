"""EFOPIC Customer Feedback backend (Flask + SQLite)."""
import csv
import hmac
import io
import os
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone

from flask import Flask, Response, jsonify, render_template_string, request

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE, "feedback.db"))
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
CATEGORIES = {"production": "Production Quality", "service": "General Service",
              "other": "Other Suggestions"}
LIMIT, WINDOW = 20, 600  # max submissions per IP address per 10 minutes
hits = {}

app = Flask(__name__, static_folder="static", static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024


def db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


with closing(db()) as conn, conn:
    conn.execute("""CREATE TABLE IF NOT EXISTS feedback (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        category TEXT NOT NULL,
        comments TEXT NOT NULL,
        created_at TEXT NOT NULL)""")


def all_feedback():
    with closing(db()) as conn:
        return conn.execute("SELECT * FROM feedback ORDER BY id DESC").fetchall()


def too_many(ip):
    now = time.time()
    recent = [t for t in hits.get(ip, []) if now - t < WINDOW]
    limited = len(recent) >= LIMIT
    if not limited:
        recent.append(now)
    hits[ip] = recent
    return limited


@app.get("/")
def home():
    return app.send_static_file("index.html")


@app.post("/api/feedback")
def submit():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Invalid request."), 400

    values = [data.get(k) for k in ("name", "category", "comments")]
    if not all(isinstance(v, str) for v in values):
        return jsonify(error="All fields are required."), 400
    name, category, comments = (v.strip() for v in values)

    if not 1 <= len(name) <= 100:
        return jsonify(error="Name must be 1 to 100 characters."), 400
    if category not in CATEGORIES:
        return jsonify(error="Please choose a valid category."), 400
    if not 1 <= len(comments) <= 3000:
        return jsonify(error="Feedback must be 1 to 3000 characters."), 400
    if too_many(request.remote_addr):
        return jsonify(error="Too many submissions. Please try again later."), 429

    with closing(db()) as conn, conn:
        conn.execute(
            "INSERT INTO feedback (name, category, comments, created_at) VALUES (?, ?, ?, ?)",
            (name, category, comments,
             datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")))
    return jsonify(ok=True), 201


def require_admin():
    """Return an error response unless the correct admin login was sent."""
    if not ADMIN_PASSWORD:
        return Response("Set ADMIN_PASSWORD to enable the admin page.", 503)
    auth = request.authorization
    if (auth and auth.type == "basic"
            and hmac.compare_digest((auth.username or "").encode(), ADMIN_USER.encode())
            and hmac.compare_digest((auth.password or "").encode(), ADMIN_PASSWORD.encode())):
        return None
    return Response("Login required.", 401,
                    {"WWW-Authenticate": 'Basic realm="EFOPIC Admin"'})


ADMIN_PAGE = """<!doctype html><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EFOPIC Feedback Admin</title>
<style>body{font-family:Segoe UI,Arial,sans-serif;margin:24px;color:#1a3a5a}
table{border-collapse:collapse;width:100%}th,td{border:1px solid #ced4da;padding:8px;
text-align:left;vertical-align:top}th{background:#0f2740;color:#fff}
td.msg{white-space:pre-wrap}</style>
<h1>EFOPIC Feedback ({{ rows|length }})</h1>
<p><a href="/admin/export.csv">Download as CSV (opens in Excel)</a></p>
<table><tr><th>#</th><th>Date (UTC)</th><th>Name</th><th>Category</th><th>Feedback</th></tr>
{% for r in rows %}<tr><td>{{ r.id }}</td><td>{{ r.created_at }}</td><td>{{ r.name }}</td>
<td>{{ categories[r.category] }}</td><td class="msg">{{ r.comments }}</td></tr>{% endfor %}
</table>"""


@app.get("/admin")
def admin():
    return require_admin() or render_template_string(
        ADMIN_PAGE, rows=all_feedback(), categories=CATEGORIES)


def excel_safe(text):
    """Stop spreadsheet programs from running customer text as a formula."""
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


@app.get("/admin/export.csv")
def export():
    denied = require_admin()
    if denied:
        return denied
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["ID", "Date (UTC)", "Name", "Category", "Feedback"])
    for r in all_feedback():
        writer.writerow([r["id"], r["created_at"], excel_safe(r["name"]),
                         CATEGORIES[r["category"]], excel_safe(r["comments"])])
    return Response("﻿" + out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=efopic_feedback.csv"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    try:
        from waitress import serve  # production-grade server
        print(f"EFOPIC running on http://localhost:{port}")
        serve(app, host="0.0.0.0", port=port)
    except ImportError:
        app.run(host="0.0.0.0", port=port)
