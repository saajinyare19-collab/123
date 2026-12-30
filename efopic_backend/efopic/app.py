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
import requests

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE, "feedback.db"))
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")
SUPABASE_TABLE = os.environ.get("SUPABASE_TABLE", "feedback")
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
    if SUPABASE_URL and SUPABASE_SERVICE_KEY:
        response = requests.get(
            f"{SUPABASE_URL}/rest/v1/{SUPABASE_TABLE}",
            headers={
                "apikey": SUPABASE_SERVICE_KEY,
                "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
            },
            params={"select": "*", "order": "id.desc"},
            timeout=10,
        )
        response.raise_for_status()
        return response.json()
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


def save_to_supabase(name, category, comments):
    """Forward a validated feedback submission to Supabase."""
    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
        return
    response = requests.post(
        f"{SUPABASE_URL}/rest/v1/{SUPABASE_TABLE}",
        headers={
            "apikey": SUPABASE_SERVICE_KEY,
            "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
            "Content-Type": "application/json",
            "Prefer": "return=minimal",
        },
        json={"name": name, "category": category, "comments": comments},
        timeout=10,
    )
    if not response.ok:
        raise RuntimeError(
            f"Supabase rejected feedback ({response.status_code}): "
            f"{response.text[:300]}"
        )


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
    try:
        save_to_supabase(name, category, comments)
    except requests.RequestException as error:
        app.logger.error("Supabase request failed: %s", error)
        return jsonify(ok=True, warning="Feedback saved locally; cloud sync is unavailable."), 201
    except RuntimeError as error:
        app.logger.error("%s", error)
        return jsonify(ok=True, warning="Feedback saved locally; cloud sync is unavailable."), 201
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


ADMIN_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EFOPIC Feedback Dashboard</title>
<style>
:root{--navy:#0f2740;--blue:#1a3a5a;--green:#28a745;--red:#dc3545;--ink:#182230;
--muted:#667085;--line:#d9e2ec;--panel:#fff;--bg:#f4f7fb}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font-family:Segoe UI,Arial,sans-serif}.shell{max-width:1180px;margin:auto;padding:32px 24px}
.topbar{display:flex;align-items:center;justify-content:space-between;gap:20px;
margin-bottom:28px}.brand{display:flex;align-items:center;gap:14px}.brand img{width:70px;
height:70px;object-fit:contain}.brand h1{font-size:26px;margin:0;color:var(--navy)}
.brand p{margin:4px 0 0;color:var(--muted)}.export{background:var(--navy);color:#fff;
padding:12px 18px;border-radius:10px;text-decoration:none;font-weight:650}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin-bottom:22px}
.stat{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:18px;
box-shadow:0 5px 18px rgba(15,39,64,.05)}.stat span{display:block;color:var(--muted);
font-size:13px}.stat strong{display:block;font-size:30px;color:var(--navy);margin-top:6px}
.toolbar{display:flex;gap:12px;flex-wrap:wrap;background:var(--panel);padding:16px;
border:1px solid var(--line);border-radius:14px;margin-bottom:16px}
.toolbar input,.toolbar select{border:1px solid var(--line);border-radius:9px;padding:11px 13px;
font:inherit;background:#fff}.toolbar input{flex:1;min-width:220px}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:14px;
overflow:hidden;box-shadow:0 8px 24px rgba(15,39,64,.06)}
table{width:100%;border-collapse:collapse}th,td{padding:15px;text-align:left;vertical-align:top}
th{background:#eef3f8;color:var(--navy);font-size:12px;text-transform:uppercase;
letter-spacing:.05em}td{border-top:1px solid var(--line)}td.msg{white-space:pre-wrap;
max-width:500px;line-height:1.55}.badge{display:inline-block;padding:5px 9px;border-radius:99px;
background:#e8f1f8;color:var(--blue);font-size:12px;font-weight:650}.date{color:var(--muted);
font-size:13px}.actions{display:flex;gap:7px;flex-wrap:wrap}.button{border:0;border-radius:8px;
padding:8px 11px;cursor:pointer;font:inherit;font-size:13px;font-weight:650;text-decoration:none}
.share{background:#e8f1f8;color:var(--blue)}.email{background:#eaf8ee;color:#18783b}
.delete{background:#fdebed;color:#b42318}.button:hover{filter:brightness(.96)}
.empty{padding:50px;text-align:center;color:var(--muted)}.toast{position:fixed;right:24px;
bottom:24px;padding:14px 18px;border-radius:10px;background:var(--navy);color:#fff;
box-shadow:0 10px 30px rgba(0,0,0,.2);opacity:0;transform:translateY(10px);
transition:.2s;pointer-events:none}.toast.show{opacity:1;transform:none}
@media(max-width:760px){.shell{padding:20px 14px}.topbar{align-items:flex-start;
flex-direction:column}.stats{grid-template-columns:repeat(2,1fr)}.panel{overflow-x:auto}
table{min-width:820px}.brand h1{font-size:22px}.brand img{width:58px;height:58px}}
</style>
</head>
<body>
<main class="shell">
<header class="topbar">
  <div class="brand"><img src="/LOGO%20Imgur.jpg" alt="EFOPIC logo"><div>
    <h1>Customer Feedback</h1><p>EFOPIC administration dashboard</p></div></div>
  <a class="export" href="/admin/export.csv">Download CSV</a>
</header>
<section class="stats">
  <article class="stat"><span>Total feedback</span><strong>{{ rows|length }}</strong></article>
  <article class="stat"><span>Production quality</span><strong>{{ rows|selectattr('category','equalto','production')|list|length }}</strong></article>
  <article class="stat"><span>General service</span><strong>{{ rows|selectattr('category','equalto','service')|list|length }}</strong></article>
  <article class="stat"><span>Suggestions</span><strong>{{ rows|selectattr('category','equalto','other')|list|length }}</strong></article>
</section>
<section class="toolbar">
  <input id="search" type="search" placeholder="Search name or feedback..." aria-label="Search feedback">
  <select id="categoryFilter" aria-label="Filter category">
    <option value="">All categories</option>
    {% for key,label in categories.items() %}<option value="{{ key }}">{{ label }}</option>{% endfor %}
  </select>
</section>
<section class="panel">
<table>
<thead><tr><th>#</th><th>Customer</th><th>Category</th><th>Feedback</th><th>Actions</th></tr></thead>
<tbody id="feedbackRows">
{% for r in rows %}
<tr data-category="{{ r.category }}" data-search="{{ r.name }} {{ r.comments }}">
  <td>{{ r.id }}</td>
  <td><strong>{{ r.name }}</strong><div class="date" data-created-at="{{ r.created_at }}">{{ r.created_at }} UTC</div></td>
  <td><span class="badge">{{ categories[r.category] }}</span></td>
  <td class="msg">{{ r.comments }}</td>
  <td><div class="actions">
    <button class="button share" data-id="{{ r.id }}" data-name="{{ r.name }}"
      data-category="{{ categories[r.category] }}" data-comments="{{ r.comments }}">Share</button>
    <a class="button email" href="mailto:?subject=EFOPIC feedback from {{ r.name|urlencode }}&body={{ r.comments|urlencode }}">Email</a>
    <button class="button delete" data-id="{{ r.id }}">Delete</button>
  </div></td>
</tr>
{% endfor %}
</tbody>
</table>
<div id="empty" class="empty" {% if rows %}hidden{% endif %}>No feedback matches your filters.</div>
</section>
</main>
<div id="toast" class="toast" role="status" aria-live="polite"></div>
<script>
const rows=[...document.querySelectorAll('#feedbackRows tr')];
const search=document.querySelector('#search');
const filter=document.querySelector('#categoryFilter');
const empty=document.querySelector('#empty');
const toast=document.querySelector('#toast');
document.querySelectorAll('[data-created-at]').forEach(element=>{
const raw=element.dataset.createdAt;
const date=new Date(raw.includes('T') ? raw : raw.replace(' ','T')+'Z');
if(!Number.isNaN(date.getTime())){
element.textContent=new Intl.DateTimeFormat(undefined,{
dateStyle:'medium',timeStyle:'medium'
}).format(date);
}});
function showToast(message){toast.textContent=message;toast.classList.add('show');
setTimeout(()=>toast.classList.remove('show'),2600)}
function filterRows(){const term=search.value.toLowerCase();const category=filter.value;
let visible=0;rows.forEach(row=>{const match=(!category||row.dataset.category===category)&&
(!term||row.dataset.search.toLowerCase().includes(term));row.hidden=!match;if(match)visible++});
empty.hidden=visible>0}
search.addEventListener('input',filterRows);filter.addEventListener('change',filterRows);
document.querySelectorAll('.share').forEach(button=>button.addEventListener('click',async()=>{
const text=`EFOPIC feedback\\nCustomer: ${button.dataset.name}\\nCategory: ${button.dataset.category}\\nFeedback: ${button.dataset.comments}`;
try{if(navigator.share){await navigator.share({title:'EFOPIC customer feedback',text})}
else{await navigator.clipboard.writeText(text);showToast('Feedback copied to clipboard')}}
catch(error){if(error.name!=='AbortError')showToast('Could not share this feedback')}}));
document.querySelectorAll('.delete').forEach(button=>button.addEventListener('click',async()=>{
if(!confirm('Delete this feedback permanently?'))return;
button.disabled=true;
try{const response=await fetch(`/admin/feedback/${button.dataset.id}`,{
method:'DELETE',headers:{'X-Admin-Action':'delete'},credentials:'same-origin'});
if(!response.ok)throw new Error();
const row=button.closest('tr');row.remove();rows.splice(rows.indexOf(row),1);
showToast('Feedback deleted');filterRows()}catch(error){showToast('Could not delete feedback');
button.disabled=false}}));
</script>
</body>
</html>"""


@app.get("/admin")
def admin():
    return require_admin() or render_template_string(
        ADMIN_PAGE, rows=all_feedback(), categories=CATEGORIES)


@app.delete("/admin/feedback/<int:feedback_id>")
def delete_feedback(feedback_id):
    denied = require_admin()
    if denied:
        return denied
    if request.headers.get("X-Admin-Action") != "delete":
        return jsonify(error="Invalid admin action."), 400
    if SUPABASE_URL and SUPABASE_SERVICE_KEY:
        response = requests.delete(
            f"{SUPABASE_URL}/rest/v1/{SUPABASE_TABLE}",
            headers={
                "apikey": SUPABASE_SERVICE_KEY,
                "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
                "Prefer": "return=representation",
            },
            params={"id": f"eq.{feedback_id}"},
            timeout=10,
        )
        response.raise_for_status()
        if not response.json():
            return jsonify(error="Feedback not found."), 404
    else:
        with closing(db()) as conn, conn:
            cursor = conn.execute("DELETE FROM feedback WHERE id = ?", (feedback_id,))
        if cursor.rowcount == 0:
            return jsonify(error="Feedback not found."), 404
    return jsonify(ok=True)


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
