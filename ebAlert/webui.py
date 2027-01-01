"""Web page to manage searches and blocked listings, plus the listener for the Telegram block button.

Run with: python3 -m ebAlert.webui   (needs WEB_PASSWORD in ~/.ebalert.env)
"""
import hashlib
import hmac
import json
import os
import threading
import time
from datetime import timezone
from urllib.parse import parse_qs, urlsplit

import requests
from flask import Flask, Response, redirect, render_template_string, request
from sqlalchemy import select

from ebAlert.core import blocklist
from ebAlert.core.config import read_env_file, settings
from ebAlert.crud.base import crud_link, get_session
from ebAlert.main import add_search
from ebAlert.models.sqlmodel import EbayBlock, EbayPost
from ebAlert.telegram.telegramclass import block_button

PORT = 8080
app = Flask(__name__)


def _password() -> str:
    # read on every request so a new password works without restarting the service
    return read_env_file().get("WEB_PASSWORD") or os.environ.get("WEB_PASSWORD") or ""


def _token(purpose: str) -> str:
    # derived from the password: no server-side state, a new password logs everyone out
    return hmac.new(_password().encode(), purpose.encode(), hashlib.sha256).hexdigest()


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


@app.before_request
def require_login():
    # a login form instead of HTTP basic auth: password manager extensions can hang the browser's prompt
    if not _password():
        return Response("WEB_PASSWORD fehlt in ~/.ebalert.env", 503)
    if request.path == "/login":
        return None
    if not _same(request.cookies.get("ebalert", ""), _token("session")):
        return redirect("/login", code=303)
    if request.method == "POST" and not _same(request.form.get("csrf", ""), _token("csrf")):
        return Response("Formular abgelaufen, bitte Seite neu laden", 400)


@app.route("/login", methods=["GET", "POST"])
def login():
    msg = None
    if request.method == "POST":
        if _same(request.form.get("password", ""), _password()):
            response = redirect("/", code=303)
            response.set_cookie("ebalert", _token("session"), max_age=90 * 24 * 3600, httponly=True,
                                samesite="Strict")
            return response
        time.sleep(1)  # slows down guessing
        msg = "Falsches Passwort."
    return render_template_string(PAGE, page="login", msg=msg, status=[], counts=(0, 0))


def search_label(url: str) -> str:
    parts = urlsplit(url)
    if "vinted." in parts.netloc:
        query = parse_qs(parts.query)
        return "Vinted: " + (" ".join(query.get("search_text", [])) or "ohne Suchtext")
    words = [s.removeprefix("s-") for s in parts.path.split("/") if s and s != "s-suchanfrage.html"]
    words = [w for w in words if not w.startswith(("k0", "c", "seite:"))] or parse_qs(parts.query).get("keywords", [])
    return " / ".join(words).replace("-", " ") or url


PAGE = """<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="light dark">
<title>ebAlert</title><style>
:root{--bg:#eef0f1;--sheet:#fff;--ink:#181c20;--soft:#59626b;--line:#d5dade;--accent:#1d49c4;--on-accent:#fff;
--alu1:#e9ebed;--alu2:#c3c8cd;--ok:#1fae5b;--bad:#e0432b;--ka:#7aa61c;--vinted:#0a8f98}
@media(prefers-color-scheme:dark){:root{--bg:#15181b;--sheet:#1e2226;--ink:#e8ebee;--soft:#9aa4ad;--line:#31373d;
--accent:#8aaaff;--on-accent:#0c1430;--alu1:#3a4046;--alu2:#272c31;--ka:#a5d13a;--vinted:#35c3cd}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:1rem/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.wrap{max-width:52rem;margin:auto;padding:0 1rem}
header{background:repeating-linear-gradient(90deg,#fff0 0 2px,#ffffff14 2px 3px),linear-gradient(var(--alu1),var(--alu2));border-bottom:1px solid #0004}
header .wrap{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:.75rem;padding-block:1.1rem}
h1{margin:0;font:700 2rem/1 Bahnschrift,"DIN Alternate","Roboto Condensed",sans-serif-condensed,sans-serif;font-stretch:condensed}
.leds{display:flex;gap:1.25rem;margin:0;padding:0;list-style:none;font-size:.9rem}
.leds li{display:flex;align-items:center;gap:.45rem}
.led{width:.75rem;height:.75rem;border-radius:50%;background:var(--ok);box-shadow:0 0 .5rem var(--ok),inset 0 0 0 1px #0005}
.down .led{background:var(--bad);box-shadow:0 0 .6rem var(--bad),inset 0 0 0 1px #0005}.down{font-weight:700}
nav{display:flex;gap:1.5rem;border-bottom:1px solid var(--line);margin-top:.5rem}
nav a{padding:.75rem 0;color:var(--soft);text-decoration:none;border-bottom:3px solid transparent;margin-bottom:-1px}
nav a[aria-current]{color:var(--ink);font-weight:600;border-color:var(--accent)}
nav span{font-variant-numeric:tabular-nums;color:var(--soft);font-weight:400;margin-left:.3rem}
main{padding-block:1.25rem 3rem}
input{width:100%;min-width:0;font:inherit;color:inherit;background:var(--sheet);border:1px solid var(--line);border-radius:.35rem;padding:.65rem .8rem}
button,summary{font:inherit;cursor:pointer}
button{white-space:nowrap;border:1px solid var(--line);border-radius:.35rem;background:var(--sheet);color:var(--ink);padding:.5rem .9rem}
button:hover{border-color:var(--soft)}
button.primary{background:var(--accent);border-color:var(--accent);color:var(--on-accent);font-weight:600}
button.danger:hover{border-color:var(--bad);color:var(--bad)}
:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
.bar{display:flex;gap:.5rem;margin-bottom:.75rem}
.msg{background:var(--sheet);border:1px solid var(--accent);border-radius:.35rem;padding:.75rem 1rem;margin:0 0 1rem}
.hint{color:var(--soft);margin:0 0 1rem}
ul.list{list-style:none;margin:0;padding:0;background:var(--sheet);border:1px solid var(--line);border-radius:.5rem;overflow:hidden}
.list li{display:grid;grid-template-columns:1fr auto;gap:.25rem 1rem;align-items:start;padding:.8rem 1rem;border-left:.4rem solid var(--ka)}
.list li+li{border-top:1px solid var(--line)}
.list li.vinted{border-left-color:var(--vinted)}
.list li[hidden]{display:none}
.title{font-weight:600;color:var(--ink);text-decoration:none;overflow-wrap:anywhere}
a.title:hover{text-decoration:underline}
.meta{color:var(--soft);font-size:.85rem;display:flex;flex-wrap:wrap;gap:0 1.25rem}
.price{color:var(--ink);font-weight:600;font-variant-numeric:tabular-nums}
.url{display:block;color:var(--soft);font-size:.8rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cell{min-width:0}
details{margin-top:.35rem;font-size:.85rem}summary{color:var(--accent);width:max-content}
details .bar{margin:.5rem 0 0}
</style></head><body>
<header><div class="wrap"><h1>ebAlert</h1>{% if page != "login" %}<ul class="leds">
{% for name, ok in status %}<li class="{{'' if ok else 'down'}}"><span class="led"></span>{{name}} {{'läuft' if ok else 'gestört'}}</li>{% else %}<li>Noch kein Lauf</li>{% endfor %}
</ul>{% endif %}</div></header>
<div class="wrap">{% if page != "login" %}<nav>
<a href="/" {% if page=="searches" %}aria-current="page"{% endif %}>Suchen<span>{{counts[0]}}</span></a>
<a href="/posts" {% if page=="posts" %}aria-current="page"{% endif %}>Anzeigen</a>
<a href="/blocked" {% if page=="blocked" %}aria-current="page"{% endif %}>Gesperrt<span>{{counts[1]}}</span></a></nav>{% endif %}
<main>
{% if msg %}<p class="msg" role="status">{{msg}}</p>{% endif %}

{% if page == "login" %}
<form method="post" action="/login" class="bar">
<input type="text" name="username" value="ebalert" autocomplete="username" hidden>
<input type="password" name="password" aria-label="Passwort" placeholder="Passwort" autocomplete="current-password" required autofocus>
<button class="primary">Anmelden</button></form>

{% elif page == "searches" %}
<form method="post" action="/add" class="bar"><input type="hidden" name="csrf" value="{{csrf}}">
<input type="url" name="url" aria-label="Such-URL" placeholder="Such-URL von Kleinanzeigen oder Vinted einfügen" required>
<button class="primary">Hinzufügen</button></form>
<div class="bar"><input type="search" aria-label="Suchen filtern" placeholder="Suchen filtern"
oninput="for(const r of document.querySelectorAll('.list li'))r.hidden=!r.textContent.toLowerCase().includes(this.value.toLowerCase())"></div>
<ul class="list">{% for id, label, link in rows %}<li class="{{'vinted' if 'vinted.' in link else ''}}"><div class="cell">
<span class="title">{{label}}</span><a class="url" href="{{link}}" target="_blank" rel="noreferrer">{{link}}</a>
<details><summary>Bearbeiten</summary><form method="post" action="/edit/{{id}}" class="bar"><input type="hidden" name="csrf" value="{{csrf}}">
<input type="url" name="url" aria-label="Such-URL" value="{{link}}" required><button class="primary">Speichern</button></form></details></div>
<form method="post" action="/delete/{{id}}" onsubmit="return confirm('Suche wirklich löschen?')"><input type="hidden" name="csrf" value="{{csrf}}">
<button class="danger">Löschen</button></form></li>{% else %}<li>Noch keine Suche. Oben eine Such-URL einfügen.</li>{% endfor %}</ul>

{% elif page == "posts" %}
<form class="bar"><input type="search" name="q" value="{{q}}" aria-label="Titel durchsuchen" placeholder="Titel durchsuchen"><button>Suchen</button></form>
<ul class="list">{% for p, is_blocked in rows %}<li class="{{'vinted' if p.link and 'vinted.' in p.link else ''}}"><div class="cell">
<a class="title" href="{{p.link}}" target="_blank" rel="noreferrer">{{p.title}}</a>
<div class="meta"><span class="price">{{p.price}}</span><span>{{p.date|local}}</span></div></div>
{% if is_blocked %}<span class="hint">gesperrt</span>{% else %}<form method="post" action="/block/{{p.id}}"><input type="hidden" name="csrf" value="{{csrf}}">
<input type="hidden" name="q" value="{{q}}"><button class="danger">Sperren</button></form>{% endif %}</li>
{% else %}<li>Keine Anzeigen gefunden.</li>{% endfor %}</ul>

{% else %}
<p class="hint">Diese Anzeigen werden nicht mehr an Telegram geschickt, auch wenn sie neu eingestellt werden.</p>
<ul class="list">{% for b in rows %}<li class="{{'vinted' if b.link and 'vinted.' in b.link else ''}}"><div class="cell">
<a class="title" href="{{b.link}}" target="_blank" rel="noreferrer">{{b.title}}</a><div class="meta"><span>gesperrt am {{b.date|local}}</span></div></div>
<form method="post" action="/unblock"><input type="hidden" name="csrf" value="{{csrf}}"><input type="hidden" name="key" value="{{b.key}}">
<button>Entsperren</button></form></li>{% else %}<li>Noch nichts gesperrt.</li>{% endfor %}</ul>
{% endif %}</main></div></body></html>"""


@app.template_filter("local")
def local_time(value) -> str:
    """The database stores UTC."""
    return value.replace(tzinfo=timezone.utc).astimezone().strftime("%d.%m. %H:%M") if value else ""


def _status() -> list:
    try:
        with open(settings.HEALTH_FILE_LOCATION) as f:
            health = json.load(f)
    except (OSError, ValueError):
        return []
    return [(source.capitalize(), not state.get("alerted")) for source, state in health.items()]


def render(db, page: str, rows, **extra):
    counts = (len(crud_link.get_all(db)), len(blocklist.blocked_keys(db)))
    return render_template_string(PAGE, page=page, rows=rows, counts=counts, status=_status(),
                                  csrf=_token("csrf"), msg=request.args.get("msg"), **extra)


def back(path: str, msg: str, **params):
    from urllib.parse import urlencode
    return redirect(f"{path}?{urlencode({'msg': msg, **params})}", code=303)


@app.get("/")
def searches():
    with get_session() as db:
        rows = sorted(((l.id, search_label(l.link), l.link) for l in crud_link.get_all(db)),
                      key=lambda r: r[1].lower())
        return render(db, "searches", rows)


@app.post("/add")
def add():
    with get_session() as db:
        ok, msg = add_search(db, request.form["url"])
    return back("/", msg)


@app.post("/edit/<int:link_id>")
def edit(link_id):
    with get_session() as db:
        ok, msg = add_search(db, request.form["url"], replace_id=link_id)
    return back("/", msg)


@app.post("/delete/<int:link_id>")
def delete(link_id):
    with get_session() as db:
        removed = crud_link.remove(db=db, id=link_id)
    return back("/", "Suche gelöscht." if removed else "Suche nicht gefunden.")


@app.get("/posts")
def posts():
    q = request.args.get("q", "").strip()
    with get_session() as db:
        query = select(EbayPost).order_by(EbayPost.id.desc()).limit(100)
        if q:
            query = query.where(EbayPost.title.contains(q, autoescape=True))
        keys = blocklist.blocked_keys(db)
        rows = [(p, blocklist.block_key(p.title, p.link, p.price) in keys) for p in db.execute(query).scalars()]
        return render(db, "posts", rows, q=q)


@app.post("/block/<int:row_id>")
def block(row_id):
    with get_session() as db:
        post = db.get(EbayPost, row_id)
        if post:
            blocklist.block(db, post.title, post.link, post.price)
    return back("/posts", "Gesperrt." if post else "Anzeige nicht gefunden.", q=request.form.get("q", ""))


@app.get("/blocked")
def blocked():
    with get_session() as db:
        rows = db.execute(select(EbayBlock).order_by(EbayBlock.id.desc())).scalars().all()
        return render(db, "blocked", rows)


@app.post("/unblock")
def unblock():
    with get_session() as db:
        blocklist.unblock(db, request.form["key"])
    return back("/blocked", "Entsperrt.")


def telegram_api(method: str, **params) -> dict:
    url = f"https://api.telegram.org/bot{settings.TOKEN}/{method}"
    return requests.post(url, json=params, timeout=params.get("timeout", 5) + 10).json()


def handle_callback(callback: dict, api=telegram_api) -> None:
    """A press on the button under a message: data is "b:<ad id>" (block) or "u:<ad id>" (undo)."""
    if str(callback.get("from", {}).get("id")) != str(settings.CHAT_ID):
        return
    action, _, post_id = callback.get("data", "").partition(":")
    if action not in ("b", "u") or not post_id.isdigit():
        return
    with get_session() as db:
        post = db.execute(select(EbayPost).where(EbayPost.post_id == int(post_id)).limit(1)).scalar()
        if post and action == "b":
            blocklist.block(db, post.title, post.link, post.price)
        elif post:
            blocklist.unblock(db, blocklist.block_key(post.title, post.link, post.price))
    text = "Anzeige nicht gefunden" if not post else "Gesperrt" if action == "b" else "Wieder erlaubt"
    api("answerCallbackQuery", callback_query_id=callback["id"], text=text)
    message = callback.get("message")
    if post and message:
        api("editMessageReplyMarkup", chat_id=message["chat"]["id"], message_id=message["message_id"],
            reply_markup=block_button(post_id, blocked=action == "b"))


def listen_telegram() -> None:
    offset = 0
    while True:
        try:
            result = telegram_api("getUpdates", offset=offset, timeout=50, allowed_updates=["callback_query"])
            if not result.get("ok"):
                print(f"<< telegram getUpdates: {result.get('description')}", flush=True)
                time.sleep(30)
            for update in result.get("result", []):
                offset = update["update_id"] + 1
                if "callback_query" in update:
                    handle_callback(update["callback_query"])
        except Exception as exc:  # keep listening; only the type, the message would contain the bot token
            print(f"<< telegram listener: {type(exc).__name__}", flush=True)
            time.sleep(10)


if __name__ == "__main__":
    threading.Thread(target=listen_telegram, daemon=True).start()
    # ponytail: Flask's built-in server, one user on the home LAN; put waitress in front if it ever matters
    app.run(host="0.0.0.0", port=PORT, threaded=True)
