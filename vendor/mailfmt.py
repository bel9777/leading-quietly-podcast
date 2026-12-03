# Exact copy of fleet-watchdog/mailfmt.py (laptop copy), copied 2026-12-02. Refresh by re-copying; do not edit here.
"""mailfmt - the one shared formatter for the emails the loops send to Brian.

Every loop still builds the same plain text it always has. Right after
msg.set_content(text) the sender calls attach(msg, subject, text), which adds a
text/html twin: headings, status marks, bullets, bold lead-ins, "do/say"
callouts, clickable links. Mail clients show the HTML. The text/plain part is
untouched, so anything that reads the text (agents, checks, greps) sees exactly
what it saw before.

Contract
  * stdlib only, no network in render()/attach().
  * attach() never raises. Any fault leaves the plain-text email as it was.
  * Nothing is dropped or reworded. The formatter only adds structure.
  * Machine-read mail ([Duet State], [Duet Log], [Agent Log]) is left plain.

Sender hook (same five lines in every repo, loaded by path so nothing in this
folder can shadow a module in the calling repo):

    try:  # readable HTML twin (shared formatter); a fault leaves the plain email as is
        import importlib.util as _iu, os as _os
        _s = _iu.spec_from_file_location("mailfmt", _os.path.expanduser(r"~\\fleet-watchdog\\mailfmt.py"))
        _m = _iu.module_from_spec(_s); _s.loader.exec_module(_m); _m.attach(msg, subject, text)
    except Exception:
        pass

CLI
  py mailfmt.py preview body.txt [out.html]        render a body, write the HTML
  py mailfmt.py send --subject S --body-file F     send a formatted email to Brian's own
                                                   mailbox (sessions and in-app tasks)

Tests: py -B -m unittest test_mailfmt
"""
from __future__ import annotations

import html as _h
import re

__all__ = ["render", "attach"]

FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
MONO = "Consolas,Menlo,monospace"
INK, SOFT, MUTED, FAINT, LINE = "#1f2933", "#3d4852", "#5b6770", "#8a949c", "#e3e7ea"
ACCENT, ACCENT_INK, TINT = "#AED5E7", "#1d4e63", "#f1f6f9"
BASE = f"font-family:{FONT};font-size:15px;line-height:1.5;color:{INK}"
TONE = {  # tone -> (text colour, background)
    "bad": ("#b42318", "#fdebe9"), "warn": ("#8a4b08", "#fdf1d8"), "ok": ("#1a7f4b", "#e4f5eb"),
    "queue": ("#175cd3", "#e7effc"), "mute": ("#5b6770", "#eef1f3"),
}
STATUS = {"FAIL": "bad", "FAILED": "bad", "DOWN": "bad", "ERROR": "bad", "WARN": "warn",
          "STALE": "warn", "QUEUE": "queue", "OK": "ok", "SKIP": "mute"}
ACTION_KEYS = {"do/say", "do this", "try this", "fix", "next step", "action"}
ABBREV = re.compile(r"(?:\b(?:e\.g|i\.e|vs|approx|est|No|St|Dr|Mr|Mrs|Ms|Inc|Co|Jan|Feb|Mar|Apr|Jun|Jul|"
                    r"Aug|Sep|Sept|Oct|Nov|Dec)|\b[A-Z])\.$")
DASHES = "-—–"

RE_RULE = re.compile(r"^([-=_*])\1{3,}$")
RE_LABEL = re.compile(r"^-{2,}\s*(\S.*?)\s*-{2,}$")
RE_MDHEAD = re.compile(r"^(#{1,3})\s+(\S.*)$")
RE_STATUS = re.compile(r"^(FAIL|FAILED|DOWN|ERROR|WARN|STALE|QUEUE|OK|ok|SKIP)\s+(\S.*)$")
RE_BULLET = re.compile(r"^[-*•]\s+(\S.*)$")
RE_NUM = re.compile(r"^(\d{1,3})[.)]\s+(\S.*)$")
RE_KV = re.compile(r"^([A-Za-z][A-Za-z0-9 /_.,'()+#&-]{0,44}?):\s+(\S.*)$")
RE_HEADSEP = re.compile(r"\s+[" + DASHES + r"]\s+|\s*\(|:\s+|:$")
RE_TITLE = re.compile(r"^[^.!?:]{3,48}\s[" + DASHES + r"]\s\S[^!?]{2,60}$")
RE_CHIP = re.compile(r"^\[([^\]\n]{1,64})\]\s*")
RE_TAILCHIP = re.compile(r"\s{2,}\[([^\]\n]{1,40})\]$")
RE_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(\[])")
RE_TOK = re.compile(
    r"(?P<url>https?://[^\s<>\"]+)"
    r"|(?P<path>(?<![\w/\\])(?:[A-Za-z]:\\|~\\)[^\s\"<>|*?]+)"
    r"|(?P<code>`[^`\n]+`)"
    r"|(?P<bold>\*\*[^*\n]+\*\*)")
RE_WORD = re.compile(r"(?<![\w-])(FAIL|FAILED|DOWN|WARN|OK)(?![\w-])")
SKIP_SUBJECT = re.compile(r"^\s*\[(Duet State|Duet Log|Agent Log)\]", re.I)


# ---------------------------------------------------------------- inline text

def _e(s):
    return _h.escape(s, quote=False)


def _plain(t, tone=True):
    t = _e(t)
    if tone:
        t = RE_WORD.sub(lambda m: f'<b style="color:{TONE[STATUS[m.group(1)]][0]}">{m.group(1)}</b>', t)
    return t.replace(" | ", f' <span style="color:#b9c1c7">|</span> ')


def _trail(tok):
    """Split sentence punctuation off the end of a URL or path."""
    m = re.search(r"[.,;:!?)\]'\"]+$", tok)
    if not m:
        return tok, ""
    core, tail = tok[:m.start()], tok[m.start():]
    while tail.startswith(")") and core.count("(") > core.count(")"):
        core, tail = core + ")", tail[1:]
    return core, tail


def _short(url, n=56):
    d = re.sub(r"^https?://(www\.)?", "", url).rstrip("/")
    return d if len(d) <= n else d[:n - 1] + "…"


def _inline(s, tone=True):
    out, pos = [], 0
    for m in RE_TOK.finditer(s):
        out.append(_plain(s[pos:m.start()], tone))
        tok, pos = m.group(0), m.end()
        if m.group("url"):
            url, tail = _trail(tok)
            out.append(f'<a href="{_h.escape(url, quote=True)}" style="color:#175cd3;word-break:break-all">'
                       f'{_e(_short(url))}</a>{_e(tail)}')
        elif m.group("path"):
            p, tail = _trail(tok)
            out.append(f'<span style="font-family:{MONO};font-size:13px;color:{MUTED};word-break:break-all">'
                       f'{_e(p)}</span>{_e(tail)}')
        elif m.group("code"):
            out.append(f'<span style="font-family:{MONO};font-size:13px;background:#f3f5f6;padding:1px 4px;'
                       f'border-radius:3px;word-break:break-all">{_e(tok[1:-1])}</span>')
        else:
            out.append(f"<b>{_plain(tok[2:-2], tone)}</b>")
    out.append(_plain(s[pos:], tone))
    return "".join(out)


def _chip(label):
    u = label.upper()
    tone = ("bad" if re.match(r"BLOCK|FAIL", u) else "warn" if re.match(r"ONE-WAY|FLAG|WARN|CHECK", u)
            else "queue" if re.match(r"TWO-WAY|QUEUE|WATCH|TRY|UPDATE", u)
            else "ok" if re.match(r"STRONG|OK|DONE", u) else "mute")
    fg, bg = TONE[tone]
    return (f'<span style="display:inline-block;font-size:11px;font-weight:700;letter-spacing:.3px;line-height:1.5;'
            f'padding:1px 8px;border-radius:10px;background:{bg};color:{fg}">{_e(label)}</span>')


def _split_dash(t):
    """'name - detail' at the first spaced dash outside parentheses."""
    depth = 0
    for i, c in enumerate(t):
        if c == "(":
            depth += 1
        elif c == ")":
            depth = max(0, depth - 1)
        elif depth == 0 and c in DASHES and 0 < i < len(t) - 1 and t[i - 1] == " " and t[i + 1] == " ":
            return t[:i - 1], t[i + 2:]
    return t, ""


def _lead(t, limit=72, sep=True):
    """(head, tail) with head + tail == t. head is the part worth bolding: a leading run of
    CAPS words, else (when sep) the text before the first ': ' or spaced dash."""
    words, n, strong = t.split(" "), 0, False
    for w in words:
        if not w or any(c.islower() for c in w):
            break
        strong = strong or sum(c.isupper() for c in w) >= 2
        n += 1
    if strong and n < len(words):
        head = " ".join(words[:n])
        if 2 <= len(head) <= limit:
            return head, t[len(head):]
    if not sep:
        return "", t
    cut = None
    m = re.search(r":\s", t)
    if m:
        cut = m.start() + 1
    d = re.search(r"\s[" + DASHES + r"]\s", t)
    if d and (cut is None or d.start() < cut):
        cut = d.start()
    if cut and 2 <= cut <= limit and t[cut:].strip():
        return t[:cut], t[cut:]
    return "", t


def _first_sentence(t, lo=40, hi=260):
    for m in RE_SENT.finditer(t):
        i = m.start()
        if i < lo:
            continue
        if i > hi:
            break
        before = t[:i]
        if ABBREV.search(before) or before.count("(") > before.count(")"):
            continue
        return before, t[m.end():]
    return t, ""


def _enum(t):
    """Break '(1) ... (2) ...' runs onto their own lines."""
    if "(1) " in t and "(2) " in t:
        parts = re.split(r"\s+(?=\(\d{1,2}\)\s)", t)
        return _inline(parts[0]) + "".join(f'<div style="margin-top:4px">{_inline(p)}</div>' for p in parts[1:])
    return _inline(t)


def _chips_off(t):
    chips = []
    while True:
        m = RE_CHIP.match(t)
        if not m or not t[m.end():].strip():
            return chips, t
        chips.append(m.group(1))
        t = t[m.end():]


def _has_lead(t, split=True):
    """Would _item() bold a lead-in on this text? Used to style a whole list one way."""
    t = _chips_off(t)[1]
    first = _first_sentence(t)[0] if split and len(t) > 300 else t
    return bool(_lead(first)[0])


def _item(t, lead=True, split=True, bold_all=False, sep=True):
    """Body of a bullet, numbered item or chip-led line."""
    chips, t = _chips_off(t)
    tail_chip = ""
    m = RE_TAILCHIP.search(t)
    if m:
        tail_chip, t = " " + _chip(m.group(1)), t[:m.start()]
    first, rest = _first_sentence(t) if split and len(t) > 300 else (t, "")
    if bold_all:
        body = f"<b>{_inline(first)}</b>"
    else:
        head, tail = _lead(first, sep=sep) if lead else ("", first)
        body = (f"<b>{_inline(head)}</b>" if head else "") + _enum(tail)
    chip_html = " ".join(_chip(c) for c in chips)
    if chips and sum(len(c) for c in chips) > 16:
        chip_html = f'<div style="margin:0 0 5px">{chip_html}</div>'
    elif chips:
        chip_html += " "
    out = chip_html + body + tail_chip
    if rest:
        out += f'<div style="margin-top:6px;font-size:14px;color:{SOFT}">{_enum(rest)}</div>'
    return out


# -------------------------------------------------------------------- parsing

def _kv(s):
    m = RE_KV.match(s)
    if m and len(m.group(1).split()) <= 5:
        return m.group(1), m.group(2)
    return None


def _caps_heading(s):
    """(head, detail) when the line is an ALL-CAPS section heading, else None."""
    if len(s) > 110 or not s[0].isalpha():
        return None

    def head_of(x):
        m = RE_HEADSEP.search(x)
        return x[:m.start()] if m else x

    def caps(x):
        return sum(c.isalpha() for c in x) >= 3 and not any(c.islower() for c in x)

    head = head_of(s)
    if not caps(head):
        return None
    rest = s[len(head):]
    if rest.startswith(":"):  # "LABEL: sentence" is a labelled line unless the rest is caps too
        tail = rest[1:].strip()
        if not tail:
            return head, ""
        th = head_of(tail)
        if not caps(th):
            return None
        head, rest = f"{head}: {th}", tail[len(th):]
    rest = rest.strip()
    if rest[:1] in DASHES and rest[1:2] == " ":
        rest = rest[2:]
    return head, rest


def _classify(s):
    if RE_RULE.match(s):
        return {"kind": "rule"}
    m = RE_LABEL.match(s)
    if m:
        return {"kind": "label", "text": m.group(1)}
    m = RE_MDHEAD.match(s)
    if m:
        return {"kind": "head", "text": m.group(2), "detail": "", "level": len(m.group(1))}
    m = RE_STATUS.match(s)
    if m:
        return {"kind": "status", "word": m.group(1), "text": m.group(2)}
    m = RE_BULLET.match(s)
    if m:
        return {"kind": "bullet", "text": m.group(1)}
    m = RE_NUM.match(s)
    if m:
        return {"kind": "num", "n": m.group(1), "text": m.group(2)}
    h = _caps_heading(s)
    if h:
        return {"kind": "head", "text": h[0], "detail": h[1], "level": 2}
    return {"kind": "para", "text": s}


CONTAINERS = {"para", "bullet", "num", "status"}


def _parse(text):
    blocks, cur, gap = [], None, False
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").expandtabs(4).split("\n"):
        line = raw.rstrip()
        s = line.strip()
        if not s:
            gap = True
            continue
        indent = len(line) - len(line.lstrip(" "))
        if cur is not None and cur["kind"] in CONTAINERS and indent > cur["indent"]:
            cur["kids"].append({"text": s, "gap": gap})
            gap = False
            continue
        b = _classify(s)
        b.update(indent=indent, gap=gap, kids=[])
        # hard-wrapped prose: glue a continuation line back onto its sentence
        if (b["kind"] == "para" and cur is not None and cur["kind"] == "para" and not gap
                and not cur["kids"] and cur["indent"] == indent and len(cur["text"]) >= 60
                and cur["text"][-1] not in ".:;!?)" and not _kv(s) and not RE_CHIP.match(s)
                and not _kv(cur["text"])):
            cur["text"] += " " + s
            continue
        blocks.append(b)
        cur, gap = b, False
    if blocks and blocks[0]["kind"] == "head":
        blocks[0]["level"] = 1
    elif blocks and blocks[0]["kind"] == "para" and not blocks[0]["kids"] and RE_TITLE.match(blocks[0]["text"]):
        head, detail = _split_dash(blocks[0]["text"])
        blocks[0].update(kind="head", text=head, detail=detail, level=1)
    _style_runs(blocks)
    return blocks


def _style_runs(blocks):
    """Style each run of consecutive bullets (or numbered items) one way, so a list never
    mixes cards with plain rows or bolds a lead-in on only a few of its items."""
    i = 0
    while i < len(blocks):
        k = blocks[i]["kind"]
        j = i + 1
        if k in ("bullet", "num"):
            while j < len(blocks) and blocks[j]["kind"] == k:
                j += 1
            run = blocks[i:j]
            card = any(len(b["text"]) > 220 or len(b["kids"]) >= 2
                       or any((_kv(x["text"]) or ("",))[0].lower() in ACTION_KEYS for x in b["kids"])
                       for b in run)
            sep = sum(_has_lead(b["text"], split=(k == "bullet")) for b in run) >= 0.6 * len(run)
            for b in run:
                b["card"], b["sep"] = card, sep
        i = j


# ------------------------------------------------------------------ rendering

def _row(mark, body, mt=3, w=20, size=15, color=INK):
    td = f"padding:0;font-family:{FONT};font-size:{size}px;line-height:1.5;color:{color}"
    return (f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" '
            f'style="margin:{mt}px 0 0;border-collapse:collapse"><tr>'
            f'<td width="{w}" valign="top" style="width:{w}px;{td}">{mark}</td>'
            f'<td valign="top" style="{td}">{body}</td></tr></table>')


def _kv_html(key, val):
    return f'<b>{_e(key)}:</b> {_inline(val)}'


def _line(t):
    """One plain line: 'key: value', several keys on a line, an order number, or text."""
    chunks = re.split(r"\s{3,}", t)
    if len(chunks) > 1 and all(_kv(c) for c in chunks):
        return f' <span style="color:{FAINT}">&middot;</span> '.join(_kv_html(*_kv(c)) for c in chunks)
    kv = _kv(t)
    if kv:
        return _kv_html(*kv)
    m = re.match(r"^(#\d+)(\s.*)?$", t)
    if m:
        return f"<b>{_e(m.group(1))}</b>{_inline(m.group(2) or '')}"
    if RE_CHIP.match(t):
        return _item(t, lead=False, split=False)
    return _inline(t)


def _kid(k, size=14, color=SOFT):
    t, mt = k["text"], (8 if k["gap"] else 3)
    style = f"margin:{mt}px 0 0;font-size:{size}px;color:{color}"
    m = RE_BULLET.match(t)
    if m:
        return _row("&bull;", _item(m.group(1), split=False, sep=False), mt, 16, size, color)
    if RE_RULE.match(t):
        return f'<div style="margin:10px 0;border-top:1px solid {LINE};font-size:0;line-height:0">&nbsp;</div>'
    kv = _kv(t)
    if kv and kv[0].lower() in ACTION_KEYS:
        return (f'<div style="margin:8px 0 0;padding:8px 11px;background:{TINT};border-left:3px solid {ACCENT};'
                f'border-radius:4px;font-size:14px;color:{INK}"><span style="font-size:11px;font-weight:700;'
                f'letter-spacing:.5px;text-transform:uppercase;color:{ACCENT_INK}">{_e(kv[0])}</span><br>'
                f'{_inline(kv[1])}</div>')
    if len(t) > 2 and t[0] in "\"“" and t[-1] in "\"”":
        return (f'<div style="{style};padding-left:10px;border-left:3px solid {LINE};font-style:italic">'
                f'{_inline(t)}</div>')
    return f'<div style="{style}">{_line(t)}</div>'


def _status(b, mt):
    tone = STATUS[b["word"].upper()]
    fg, bg = TONE[tone]
    name, detail = _split_dash(b["text"])
    if tone in ("ok", "mute"):
        mark = "&#10003;" if tone == "ok" else "&ndash;"
        body = _inline(name, False) + (f' <span style="color:{MUTED}">{_inline(detail, False)}</span>'
                                       if detail else "")
        body += "".join(_kid(k, 13, MUTED) for k in b["kids"])
        return _row(f'<span style="color:{fg};font-weight:700">{mark}</span>', body, mt, 20, 14)
    pill = (f'<span style="display:inline-block;font-size:11px;font-weight:700;letter-spacing:.4px;padding:1px 8px;'
            f'border-radius:10px;background:{fg};color:#ffffff">{_e(b["word"].upper())}</span>')
    body = f'{pill} <b>{_inline(name)}</b>' + (f'<div style="margin-top:3px;font-size:14px;color:{SOFT}">'
                                                f'{_inline(detail)}</div>' if detail else "")
    body += "".join(_kid(k, 13, SOFT) for k in b["kids"])
    return (f'<div style="margin:{max(mt, 8)}px 0 0;padding:9px 12px;background:{bg};border-left:3px solid {fg};'
            f'border-radius:4px">{body}</div>')


def _block(b, first):
    k, mt = b["kind"], (14 if b["gap"] else 3)
    if first:
        mt = 0
    if k == "rule":
        return f'<div style="margin:14px 0;border-top:1px solid {LINE};font-size:0;line-height:0">&nbsp;</div>'
    if k == "label":
        caps = "letter-spacing:.8px;text-transform:uppercase;" if len(b["text"]) <= 24 else ""
        return (f'<div style="margin:20px 0 6px;font-size:11px;font-weight:700;{caps}'
                f'color:{FAINT}">{_e(b["text"])}</div>')
    if k == "head":
        detail = b.get("detail") or ""
        if b["level"] == 1:
            sub = f'<div style="font-size:14px;font-weight:400;color:{MUTED}">{_inline(detail)}</div>' if detail else ""
            return (f'<div style="margin:{0 if first else 20}px 0 10px;font-size:20px;line-height:1.3;font-weight:700;'
                    f'color:{INK}">{_inline(b["text"])}{sub}</div>')
        sub = (f' <span style="font-weight:400;letter-spacing:0;color:{MUTED}">{_inline(detail)}</span>'
               if detail else "")
        return (f'<div style="margin:{0 if first else 24}px 0 8px;padding:0 0 5px;border-bottom:2px solid {ACCENT};'
                f'font-size:13px;font-weight:700;letter-spacing:.5px;color:{ACCENT_INK}">{_inline(b["text"])}{sub}</div>')
    if k == "status":
        return _status(b, mt)
    kids = "".join(_kid(x) for x in b["kids"])
    sep = b.get("sep", True)
    if k == "bullet":
        if b.get("card"):
            return (f'<div style="margin:{10 if not first else 0}px 0 0;padding:11px 13px;border:1px solid {LINE};'
                    f'border-radius:8px">{_item(b["text"], sep=sep)}{kids}</div>')
        return _row(f'<span style="color:{ACCENT_INK}">&bull;</span>', _item(b["text"], sep=sep) + kids,
                    max(mt, 4) + (3 if b["kids"] else 0), 18)
    if k == "num":
        body = _item(b["text"], bold_all=bool(b["kids"]), split=False, sep=sep) + kids
        return _row(f'<b style="color:{ACCENT_INK}">{_e(b["n"])}.</b>', body, max(mt, 6) + (6 if b["kids"] else 0), 26)
    t = b["text"]
    weight = (";font-weight:600" if t.endswith(":") and len(t) <= 70 and ". " not in t and not _kv(t) else "")
    return f'<div style="margin:{mt}px 0 0{weight}">{_line(t)}{kids}</div>'


def _fallback(text):
    return (f'<div style="{BASE};white-space:pre-wrap">{_e(text)}</div>')


def render(text, subject=""):
    """Plain-text email body -> a complete HTML document. Never raises."""
    text = text if isinstance(text, str) else str(text or "")
    try:
        blocks = _parse(text)
        inner = "".join(_block(b, i == 0) for i, b in enumerate(blocks)) or _fallback(text)
    except Exception:
        inner = _fallback(text)
    return ('<!doctype html><html><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{_e(subject or "")}</title></head><body style="margin:0;padding:0;background:#ffffff">'
            f'<div style="max-width:680px;padding:2px 2px 24px;{BASE}">{inner}</div></body></html>')


def attach(msg, subject, text):
    """Add the HTML twin to an EmailMessage that already has its text set. True when added.
    Call it before any add_attachment(). Never raises."""
    try:
        if not isinstance(text, str) or not text.strip() or SKIP_SUBJECT.match(subject or ""):
            return False
        msg.add_alternative(render(text, subject), subtype="html")
        return True
    except Exception:
        return False


# ------------------------------------------------------------------------ CLI

def _send(subject, text, to=None):
    import base64, json, os, urllib.parse, urllib.request
    from email.message import EmailMessage
    d = os.path.expanduser(r"~\.gmail-mcp")
    keys = json.load(open(os.path.join(d, "gcp-oauth.keys.json"), encoding="utf-8"))
    keys = keys.get("installed") or keys.get("web")
    creds = json.load(open(os.path.join(d, "credentials.json"), encoding="utf-8"))
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=urllib.parse.urlencode({
        "client_id": keys["client_id"], "client_secret": keys["client_secret"],
        "refresh_token": creds["refresh_token"], "grant_type": "refresh_token"}).encode())
    with urllib.request.urlopen(req, timeout=30) as r:
        tok = json.loads(r.read())["access_token"]
    auth = {"Authorization": f"Bearer {tok}"}
    with urllib.request.urlopen(urllib.request.Request(
            "https://gmail.googleapis.com/gmail/v1/users/me/profile", headers=auth), timeout=30) as r:
        me = json.loads(r.read())["emailAddress"]
    msg = EmailMessage()
    msg["To"], msg["From"], msg["Subject"] = to or me, me, subject
    msg.set_content(text)
    attach(msg, subject, text)
    req = urllib.request.Request(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
        data=json.dumps({"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}).encode(),
        headers={**auth, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())["id"]


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Shared email formatter: preview a body or send a formatted email.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("preview", help="render a text body to HTML")
    p.add_argument("body")
    p.add_argument("out", nargs="?")
    p.add_argument("--subject", default="")
    s = sub.add_parser("send", help="send a formatted email (default recipient: this mailbox)")
    s.add_argument("--subject", required=True)
    s.add_argument("--body-file", required=True)
    s.add_argument("--to", default=None)
    a = ap.parse_args(argv)
    if a.cmd == "preview":
        out = a.out or (a.body + ".html")
        with open(a.body, encoding="utf-8") as f:
            page = render(f.read(), a.subject)
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(page)
        print(f"wrote {out} ({len(page)} bytes)")
    else:
        with open(a.body_file, encoding="utf-8") as f:
            print("sent", _send(a.subject, f.read(), a.to))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
