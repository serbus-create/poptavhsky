#!/usr/bin/env python3
"""Pošle e-mail s dnešními novými položkami. Běží po poptavhsky.py.

Potřebuje proměnné prostředí (v GitHubu jako Secrets): SMTP_HOST, SMTP_PORT,
SMTP_USER, SMTP_PASS, MAIL_TO. Volitelně SITE_URL (odkaz na web).
Když chybí, tiše skončí – skript tak nikdy neshodí denní běh.
"""
import json, os, smtplib, sys
from datetime import datetime
from email.message import EmailMessage
from html import escape
from pathlib import Path

MAX_ITEMS = 40
env = os.environ
need = ["SMTP_HOST", "SMTP_USER", "SMTP_PASS", "MAIL_TO"]
if any(not env.get(k) for k in need):
    print("notify: chybí SMTP nastavení, e-mail se neposílá.")
    sys.exit(0)

today = datetime.now().strftime("%Y-%m-%d")
store = json.loads((Path(__file__).parent / "docs" / "items.json").read_text(encoding="utf8"))
new = sorted((r for r in store.values() if r["first_seen"] == today),
             key=lambda r: -r["score"])
if not new:
    print("notify: dnes nic nového.")
    sys.exit(0)

rows = []
for r in new[:MAX_ITEMS]:
    facts = " · ".join(x for x in (r.get("company"), r.get("location"), r.get("salary")) if x)
    tags = r["source"] + (" · remote" if r.get("remote") else "")
    rows.append(
        f'<p style="margin:0 0 14px"><a href="{escape(r["url"])}" style="font-weight:700;'
        f'color:#094ef0;text-decoration:none">{escape(r["title"])}</a><br>'
        f'<span style="color:#6b6670;font-size:13px">{escape(tags)}'
        f'{" · " + escape(facts) if facts else ""} · shoda {r["score"]}</span></p>')
more = f"<p>…a dalších {len(new) - MAX_ITEMS} na webu.</p>" if len(new) > MAX_ITEMS else ""
site = env.get("SITE_URL", "")
link = f'<p><a href="{escape(site)}">Otevřít poptavhsky.</a></p>' if site else ""

msg = EmailMessage()
msg["Subject"] = f"poptavhsky.: {len(new)} nových poptávek ({today})"
msg["From"] = env["SMTP_USER"]
msg["To"] = env["MAIL_TO"]
msg.set_content(f"{len(new)} nových položek:\n\n" + "\n".join(f"- {r['title']}\n  {r['url']}" for r in new[:MAX_ITEMS]))
msg.add_alternative(f'<div style="font-family:system-ui,sans-serif;max-width:640px">'
                    f'<h2>{len(new)} nových poptávek</h2>{"".join(rows)}{more}{link}</div>', subtype="html")

try:
    port = int(env.get("SMTP_PORT") or 465)
    cls = smtplib.SMTP_SSL if port == 465 else smtplib.SMTP
    with cls(env["SMTP_HOST"], port, timeout=30) as s:
        if port != 465:
            s.starttls()
        s.login(env["SMTP_USER"], env["SMTP_PASS"])
        s.send_message(msg)
    print(f"notify: odesláno ({len(new)} položek).")
except Exception as e:
    print(f"notify: odeslání selhalo: {e}", file=sys.stderr)
