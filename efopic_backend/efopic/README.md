# EFOPIC Customer Feedback

## Run it (Python 3.10 or newer)
Open a terminal in this folder.

Windows (PowerShell):

    py -m pip install -r requirements.txt
    $env:ADMIN_PASSWORD="choose-a-strong-password"
    py app.py

Mac / Linux:

    python3 -m pip install -r requirements.txt
    ADMIN_PASSWORD="choose-a-strong-password" python3 app.py

- Customer form: http://localhost:5000
- Admin list and CSV download: http://localhost:5000/admin (user: admin)

Open the form through that address, not by double-clicking index.html.

## Files
- app.py: the backend
- static/index.html: the form
- static/LOGO Imgur.jpg: put your logo here (same name)
- feedback.db: created on first run. This holds your data, so back it up.

## Before putting it online
- Use hosting with HTTPS (the admin password must not travel unencrypted).
- Use hosting with a persistent disk, or feedback.db can be erased on restart.
- Behind a proxy, all visitors may share one IP, so the limit of 20
  submissions per 10 minutes applies to everyone together. Adjust LIMIT
  in app.py or configure the proxy headers.
