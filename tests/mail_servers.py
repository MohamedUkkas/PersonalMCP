"""Small local mail servers, so the tests use the real SMTP and IMAP protocols."""

from __future__ import annotations

import imaplib
import re
import smtplib
import socketserver
import threading
from email import message_from_bytes, policy

from aiosmtpd.controller import Controller
from aiosmtpd.smtp import AuthResult

from integrations.email_account import EmailAccount

ADDRESS, PASSWORD = "me@example.com", "app-password"


class _Smtp:
    def __init__(self):
        self.sent = []
        self.answer = None

    async def handle_DATA(self, server, session, envelope):
        if self.answer:
            return self.answer
        self.sent.append(message_from_bytes(envelope.content, policy=policy.default))
        return "250 OK"

    async def handle_RCPT(self, server, session, envelope, address, options):
        if address.startswith("nobody@"):
            return "550 No such user"
        envelope.rcpt_tos.append(address)
        return "250 OK"


class _Imap(socketserver.StreamRequestHandler):
    def handle(self):
        def say(line):
            self.wfile.write(line + b"\r\n")

        say(b"* OK ready")
        for raw in self.rfile:
            tag, _, command = raw.decode().strip().partition(" ")
            name = command.upper()
            self.server.commands.append(command)
            if name.startswith("CAPABILITY"):
                say(b"* CAPABILITY IMAP4rev1")
            elif name.startswith("LOGIN") and PASSWORD not in command:
                say(tag.encode() + b" NO bad login")
                continue
            elif name.startswith(("SELECT", "EXAMINE")):
                say(f"* {len(self.server.mails)} EXISTS".encode())
            elif name.startswith("UID SEARCH"):
                wanted = re.search(r'FROM "([^"]+)"', command).group(1).lower()
                uids = [
                    str(i) for i, m in enumerate(self.server.mails, 1)
                    if wanted in str(message_from_bytes(m)["From"]).lower()
                ]
                say(("* SEARCH " + " ".join(uids)).encode())
            elif name.startswith("UID FETCH"):
                uid = int(command.split()[2])
                mail = self.server.mails[uid - 1]
                self.wfile.write(
                    f"* {uid} FETCH (UID {uid} BODY[]<0> {{{len(mail)}}}\r\n".encode() + mail + b")\r\n"
                )
            say(tag.encode() + b" OK done")
            if name.startswith("LOGOUT"):
                return


class _ImapServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True


class LocalMail:
    def __init__(self):
        self.smtp = _Smtp()
        self._controller = Controller(
            self.smtp, hostname="127.0.0.1", port=0, auth_required=True, auth_require_tls=False,
            authenticator=lambda s, ses, env, mech, data: AuthResult(
                success=data.password == PASSWORD.encode(), handled=False
            ),
        )
        self._controller.port = _free_port()
        self._controller.start()
        self.imap = _ImapServer(("127.0.0.1", 0), _Imap)
        self.imap.mails, self.imap.commands = [], []
        threading.Thread(target=self.imap.serve_forever, daemon=True).start()

    def receive(self, raw: str):
        self.imap.mails.append(raw.strip().replace("\n", "\r\n").encode())

    def stop(self):
        self._controller.stop()
        self.imap.shutdown()
        self.imap.server_close()


def _free_port():
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class LocalAccount(EmailAccount):
    """The real account class, but without TLS and with local ports."""

    mail: LocalMail
    offline = False

    def _smtp(self, host):
        if self.offline:
            raise OSError("offline")
        return smtplib.SMTP("127.0.0.1", self.mail._controller.port, timeout=5)

    def _imap(self, host):
        if self.offline:
            raise OSError("offline")
        return imaplib.IMAP4("127.0.0.1", self.mail.imap.server_address[1], timeout=5)
