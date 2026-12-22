"""Local web page where the user approves actions and sends queued messages.

It listens on 127.0.0.1 only. Approving needs the PIN. Requests must come from
the page itself (Host and Origin are checked), so another website open in the
same browser cannot press buttons here.
"""

from __future__ import annotations

import os
import secrets
import threading
import time
import urllib.parse
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from automation.approval_auth import ApprovalAuthError
from automation.approvals import AWAITING, compute_content_hash
from logger import logger
from services.email_outreach_service import ACTION as SEND_EMAIL, EmailOutreachService
from services.outreach_service import FREE_INVITATION_LIMIT, OutreachService
from services.publishing_service import POST_ACTIONS, PublishingService, local_time_text

MAX_BODY_BYTES = 50_000
MAX_PIN_FAILURES = 5
LOCK_SECONDS = 60

_TITLES = {
    "publish_post": "Publish a post now",
    "schedule_post": "Schedule a post",
    "edit_post": "Edit a published post",
    "comment_post": "Comment on a post",
    "like_post": "Like a post",
    SEND_EMAIL: "Send an email",
}

_STYLE = """
:root{color-scheme:light dark;--bg:#f5f5f3;--card:#fff;--text:#1c1c1a;--muted:#63635e;--line:#dcdcd6;--accent:#0b5cab;--on:#fff;--warn:#8a4b00}
@media(prefers-color-scheme:dark){:root{--bg:#171716;--card:#222220;--text:#ececE8;--muted:#a5a59e;--line:#3a3a36;--accent:#7db8f5;--on:#10202f;--warn:#f0b866}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:16px/1.5 system-ui,sans-serif}
main{max-width:720px;margin:0 auto;padding:24px 16px 64px}h1{font-size:24px;margin:0 0 16px}
h2{font-size:18px;margin:32px 0 8px}h3{font-size:16px;margin:0}p{margin:4px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:16px;margin:12px 0}
.muted{color:var(--muted);font-size:14px}.warn{color:var(--warn)}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;border-left:3px solid var(--line);padding:4px 0 4px 12px;margin:12px 0}
form{display:inline}.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:12px}
input{font:inherit;color:inherit;background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:8px 10px;width:150px}
button{font:inherit;color:inherit;background:none;border:1px solid var(--line);border-radius:6px;padding:8px 14px;cursor:pointer}
button.main{background:var(--accent);border-color:var(--accent);color:var(--on)}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}li{margin:6px 0;overflow-wrap:anywhere}ul{padding-left:20px}
"""

_SCRIPT = """
document.querySelectorAll('[data-open]').forEach(function(button){
  button.addEventListener('click',async function(){
    var text=document.getElementById(button.dataset.text), note=button.parentNode.querySelector('.copied');
    try{await navigator.clipboard.writeText(text.textContent);note.textContent='Copied. Paste it on LinkedIn.';}
    catch(e){getSelection().selectAllChildren(text);note.textContent='Copy the selected text yourself.';}
    window.open(button.dataset.open,'_blank','noopener,noreferrer');
  });
});
window.addEventListener('focus',function(){
  var typing=[...document.querySelectorAll('input[name=pin]')].some(function(i){return i.value});
  var copied=[...document.querySelectorAll('.copied')].some(function(c){return c.textContent});
  if(!typing&&!copied)location.reload();
});
"""


def _button(action: str, label: str, **fields: Any) -> str:
    hidden = "".join(
        f'<input type="hidden" name="{escape(k)}" value="{escape(str(v))}">' for k, v in fields.items()
    )
    return f'<form method="post" action="/{action}">{hidden}<button>{escape(label)}</button></form>'


class ApprovalPageServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, address reuse would let a second program take the same port.
    allow_reuse_address = os.name != "nt"

    def __init__(self, port: int, db, publishing: PublishingService, emails=None) -> None:
        super().__init__(("127.0.0.1", port), _Handler)
        self.db = db
        self.publishing = publishing
        self.approvals = publishing.approvals
        self.outreach = OutreachService(db)
        self.emails = emails or EmailOutreachService(db, approvals=publishing.approvals)
        self.flash = ""
        self._lock = threading.Lock()
        self._failures = 0
        self._locked_until = 0.0

    # -- actions -------------------------------------------------------
    def _sign(self, action_id: str, pin: str, content_hash: str) -> str:
        """Approve one action. Returns what went wrong, or an empty string."""
        wait = self._locked_until - time.monotonic()
        if wait > 0:
            return f"Too many wrong PINs. Try again in {int(wait) + 1} seconds."
        try:
            record = self.approvals.approve(action_id, pin, expected_hash=content_hash)
        except ApprovalAuthError as exc:
            if "Wrong PIN" in str(exc):
                self._failures += 1
                if self._failures >= MAX_PIN_FAILURES:
                    self._failures = 0
                    self._locked_until = time.monotonic() + LOCK_SECONDS
            return str(exc)
        self._failures = 0
        return "" if record else "That action no longer exists."

    def approve(self, action_id: str, pin: str, content_hash: str) -> str:
        with self._lock:
            error = self._sign(action_id, pin, content_hash)
        return error or self._after_approval(self.approvals.get_pending(action_id))

    def approve_emails(self, pin: str, items: str) -> str:
        """Approve every email the page showed. ``items`` is "id:hash,id:hash"."""
        done = 0
        for item in filter(None, items.split(",")):
            action_id, _, content_hash = item.partition(":")
            record = self.approvals.get_pending(action_id)
            if not record or record["action_type"] != SEND_EMAIL:
                continue
            with self._lock:
                error = self._sign(action_id, pin, content_hash)
            if error:
                return f"{error} {done} approved." if done else error
            done += 1
        return f"{done} emails approved. They go out one by one, about a minute apart."

    def _after_approval(self, record: dict[str, Any] | None) -> str:
        if not record:
            return "That action no longer exists."
        if record["action_type"] == SEND_EMAIL:
            return self.emails.send_due(record["action_id"]).get("message", "Approved.")
        if record["action_type"] in POST_ACTIONS:
            return self.publishing.execute(record["action_id"]).get("message", "Done.")
        return "Approved."

    # -- page ----------------------------------------------------------
    def _approval_card(self, rec: dict[str, Any], has_pin: bool) -> str:
        content = rec["content"]
        action_type = rec["action_type"]
        is_edit = action_type == "edit_post" or (action_type == "publish_post" and bool(content.get("post_urn")))
        title = _TITLES["edit_post"] if is_edit else _TITLES.get(action_type, action_type)
        lines = [f"<p>{escape(rec.get('expected_result') or '')}</p>"]
        if action_type == "schedule_post":
            # Taken from the signed content, because the time can be edited later.
            lines = [f"<p>Goes out {escape(local_time_text(content['publish_at']))}.</p>"]
        text = f"<pre>{escape(str(content.get('content') or ''))}</pre>" if content.get("content") else ""
        shown = {"content", "publish_at", "post_link"}
        if content.get("post_link"):
            link = escape(content["post_link"])
            lines.append(f'<p><a href="{link}" target="_blank" rel="noopener noreferrer">Open the post</a></p>')
        if action_type == SEND_EMAIL:
            shown |= {
                "to", "subject", "follow_ups", "send_at", "attachment",
                "attachment_sha256", "contact_id", "in_reply_to",
            }
            when = f"Goes out {local_time_text(content['send_at'])}." if content.get("send_at") else "Goes out now."
            lines = [
                f"<p>To: <b>{escape(content['to'])}</b></p><p>Subject: {escape(content['subject'])}</p>",
                f"<p>Attachment: {escape(content['attachment'])}</p>" if content.get("attachment") else "",
                f"<p>{escape(when)}</p>",
            ]
            for item in content["follow_ups"]:
                text += (
                    f'<p>If there is no reply after {int(item["after_days"])} more days:</p>'
                    f"<pre>{escape(item['body'])}</pre>"
                )
        details = " · ".join(
            f"{k.replace('_', ' ')}: {v}" for k, v in content.items() if k not in shown and v is not None
        )
        content_hash = compute_content_hash(action_type, rec["target"], content)
        label = (
            "Approve schedule"
            if action_type == "schedule_post"
            else "Approve and edit now"
            if is_edit
            else "Approve and publish now"
            if action_type == "publish_post"
            else "Approve and comment"
            if action_type == "comment_post"
            else "Approve and like"
            if action_type == "like_post"
            else "Approve and send"
            if action_type == SEND_EMAIL
            else "Approve"
        )
        action_id = escape(rec["action_id"])
        approve = (
            f'<form method="post" action="/approve"><input type="hidden" name="id" value="{action_id}">'
            f'<input type="hidden" name="hash" value="{content_hash}">'
            f'<input type="password" name="pin" aria-label="PIN" placeholder="PIN" required autocomplete="off"> '
            f'<button class="main">{escape(label)}</button></form>'
            if has_pin
            else ""
        )
        return (
            f'<div class="card"><h3>{escape(title)}</h3>{"".join(lines)}'
            f"{text}"
            f'{f"""<p class="muted">{escape(details)}</p>""" if details else ""}'
            f'<p class="muted">{escape(rec.get("risks") or "")}</p>'
            f'<div class="row">{approve}{_button("reject", "Reject", id=rec["action_id"])}</div></div>'
        )

    def _outreach_card(self, item: dict[str, Any]) -> str:
        text_id = f"text-{item['touchpoint_id']}"
        who = ", ".join(x for x in (item["role"], item["company"]) if x)
        notes = ""
        if not item["has_profile_link"]:
            notes += '<p class="warn">No profile link saved, so this opens a LinkedIn search. Check it is the right person.</p>'
        if item["kind"] == "invitation" and item["characters"] > FREE_INVITATION_LIMIT:
            notes += f'<p class="warn">{item["characters"]} characters. Free accounts may be limited to {FREE_INVITATION_LIMIT}.</p>'
        kind = "Connection request" if item["kind"] == "invitation" else "Message"
        return (
            f'<div class="card"><h3>{escape(item["name"])}</h3><p class="muted">{kind} · {escape(who)}</p>'
            f'<pre id="{text_id}">{escape(item["message"])}</pre>{notes}<div class="row">'
            f'<button class="main" type="button" data-open="{escape(item["open_url"])}" data-text="{text_id}">Copy and open LinkedIn</button>'
            f'{_button("sent", "I sent it", id=item["touchpoint_id"])}'
            f'{_button("unqueue", "Remove", id=item["touchpoint_id"])}'
            f'<span class="copied muted" role="status"></span></div></div>'
        )

    def render(self, nonce: str) -> str:
        has_pin = self.approvals.authority.is_configured()
        flash, self.flash = self.flash, ""
        parts = [f'<div class="card" role="status">{escape(flash)}</div>' if flash else ""]
        if not has_pin:
            parts.append(
                '<div class="card"><h3>Set your PIN first</h3><p>You cannot approve anything yet. '
                "In a terminal in the project folder run: <b>python runner.py set-pin</b></p></div>"
            )
        waiting = self.approvals.list_all(status=AWAITING, limit=100)
        parts.append("<h2>Waiting for your approval</h2>")
        emails = [r for r in waiting if r["action_type"] == SEND_EMAIL]
        if len(emails) > 1 and has_pin:
            items = ",".join(
                f"{r['action_id']}:{compute_content_hash(r['action_type'], r['target'], r['content'])}"
                for r in emails
            )
            parts.append(
                f'<div class="card"><h3>Approve all {len(emails)} emails below</h3><p>Read them first. '
                "They go out about a minute apart.</p>"
                f'<form method="post" action="/approve-emails"><input type="hidden" name="items" value="{escape(items)}">'
                '<div class="row"><input type="password" name="pin" aria-label="PIN" placeholder="PIN" '
                'required autocomplete="off"> '
                '<button class="main">Approve all emails</button></div></form></div>'
            )
        parts += [self._approval_card(r, has_pin) for r in waiting] or ['<p class="muted">Nothing is waiting.</p>']

        parts.append("<h2>Ready for you to send</h2>")
        parts += [self._outreach_card(i) for i in self.outreach.list_queue()] or [
            '<p class="muted">No messages are ready.</p>'
        ]

        scheduled = [p for p in self.publishing.list_scheduled_posts() if p["status"] != AWAITING]
        parts.append("<h2>Scheduled posts</h2>")
        parts += [
            f'<div class="card"><h3>{escape(p["publish_at_local"])}</h3><pre>{escape(p["content"])}</pre>'
            f'<div class="row">{_button("reject", "Cancel", id=p["action_id"])}</div></div>'
            for p in scheduled
        ] or ['<p class="muted">No posts are scheduled.</p>']

        running = [e for e in self.emails.list_emails(limit=200) if e.get("next_email")]
        parts.append("<h2>Emails on their way</h2>")
        parts += [
            f'<div class="card"><h3>{escape(e["to"])}</h3><p>{escape(e["subject"])}</p>'
            f'<p class="muted">{e["sent"]} of {e["planned"]} sent. Next: {escape(e["next_email"])}</p>'
            f'<div class="row">{_button("reject", "Stop", id=e["action_id"])}</div></div>'
            for e in running
        ] or ['<p class="muted">No emails are planned.</p>']

        parts.append("<h2>Recent activity</h2>")
        seen, items = set(), []
        for note in self.db.list_notifications(limit=200):
            key = (note["title"], note["message"])
            if note["category"] == "approval" or key in seen:
                continue
            seen.add(key)
            items.append(
                f'<li><b>{escape(note["title"])}</b> {escape(note["message"])} '
                f'<span class="muted">{escape(local_time_text(note["created_at"]))}</span></li>'
            )
            if len(items) == 10:
                break
        parts.append(f"<ul>{''.join(items)}</ul>" if items else '<p class="muted">Nothing yet.</p>')
        return (
            '<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><title>LinkedIn assistant</title>'
            f'<style nonce="{nonce}">{_STYLE}</style></head><body><main><h1>LinkedIn assistant</h1>'
            f'{"".join(parts)}</main><script nonce="{nonce}">{_SCRIPT}</script></body></html>'
        )


class _Handler(BaseHTTPRequestHandler):
    server: ApprovalPageServer
    server_version = "LinkedInAssistant"
    sys_version = ""
    timeout = 30

    def log_message(self, format: str, *args: Any) -> None:
        return  # Request lines are not useful here, and nothing private may be logged.

    def _origins(self) -> set[str]:
        port = self.server.server_address[1]
        return {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _reply(self, status: int, body: str = "", headers: dict[str, str] | None = None) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        # Not "no-referrer": with it, browsers send "Origin: null" on form posts.
        self.send_header("Referrer-Policy", "same-origin")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.headers.get("Host") not in self._origins():
            return self._reply(403, "Forbidden")
        if urllib.parse.urlsplit(self.path).path != "/":
            return self._reply(404, "Not found")
        nonce = secrets.token_urlsafe(16)
        try:
            body = self.server.render(nonce)
        except Exception:
            logger.exception("Approval page failed")
            return self._reply(500, "Something went wrong. See data/server.log.")
        finally:
            self.server.db.close()
        policy = (
            f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
            "form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
        )
        self._reply(200, body, {"Content-Security-Policy": policy})

    def do_POST(self) -> None:
        origin = urllib.parse.urlsplit(self.headers.get("Origin") or "").netloc
        if self.headers.get("Host") not in self._origins() or origin not in self._origins():
            return self._reply(403, "Forbidden")
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY_BYTES:
            return self._reply(400, "Bad request")
        form = dict(urllib.parse.parse_qsl(self.rfile.read(length).decode("utf-8", "replace")))
        item_id = form.get("id", "")
        try:
            if self.path == "/approve":
                self.server.flash = self.server.approve(item_id, form.get("pin", ""), form.get("hash", ""))
            elif self.path == "/approve-emails":
                self.server.flash = self.server.approve_emails(form.get("pin", ""), form.get("items", ""))
            elif self.path == "/reject":
                done = self.server.approvals.reject(item_id, notes="Stopped on the approval page.")
                self.server.flash = "Stopped. It will not go out." if done else "Too late: it already ran."
            elif self.path == "/sent":
                done = item_id.isdigit() and self.server.outreach.mark_sent(int(item_id))
                self.server.flash = "Recorded as sent. Follow-up set for 7 days from now." if done else "Already handled."
            elif self.path == "/unqueue":
                done = item_id.isdigit() and self.server.outreach.unqueue(int(item_id))
                self.server.flash = "Removed. It stays saved as a draft." if done else "Already handled."
            else:
                return self._reply(404, "Not found")
        except Exception:
            logger.exception("Approval page action failed")
            self.server.flash = "Something went wrong. See data/server.log."
        finally:
            self.server.db.close()
        self._reply(303, headers={"Location": "/"})
