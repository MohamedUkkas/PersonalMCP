"""Background runner: approval page, scheduled posts, and routines.

It works without Claude being open. The computer must be on and you must be
signed in to it.

    python runner.py set-pin     Choose the PIN you approve actions with
    python runner.py run         Start the runner in this window
    python runner.py install     Start it by itself whenever you sign in
    python runner.py uninstall   Undo "install"
    python runner.py status      Show what is set up and what is not
    python runner.py connect-email   Connect your mailbox for outreach and LinkedIn activity
    python runner.py forget-email    Delete the saved mailbox login
    python runner.py import FILE Import your LinkedIn data archive
"""

from __future__ import annotations

import argparse
import getpass
import os
import plistlib
import socket
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for _p in [ROOT / "src", *[p for p in (ROOT / "src").iterdir() if p.is_dir()]]:
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from auth.token_manager import TokenManager  # noqa: E402
from automation.approval_auth import ApprovalAuthError, ApprovalAuthority  # noqa: E402
from automation.approval_page import ApprovalPageServer  # noqa: E402
from config import settings  # noqa: E402
from database import Database  # noqa: E402
from integrations.email_account import (  # noqa: E402
    MICROSOFT_DOMAINS,
    PROVIDERS,
    EmailAccount,
    EmailError,
)
from logger import logger  # noqa: E402
from services.background_service import BackgroundService  # noqa: E402
from services.linkedin_import import LinkedInImportService  # noqa: E402
from services.publishing_service import PublishingService  # noqa: E402

TICK_SECONDS = 20
APP_ID = "linkedin-assistant-runner"


def set_pin() -> int:
    authority = ApprovalAuthority()
    current = getpass.getpass("Current PIN: ") if authority.is_configured() else None
    new = getpass.getpass("New PIN (at least 6 characters, hidden while you type): ")
    if new != getpass.getpass("Type it again: "):
        print("The two PINs are different. Nothing was changed.")
        return 1
    try:
        authority.set_pin(new, current)
    except ApprovalAuthError as exc:
        print(exc)
        return 1
    print("PIN saved. Do not type it into a chat with Claude.")
    return 0


def connect_email() -> int:
    print("Use an app password, not your normal password. For Gmail: turn on 2-Step Verification,")
    print("then create one at https://myaccount.google.com/apppasswords")
    address = input("Your email address: ").strip().lower()
    domain = address.rpartition("@")[2]
    if not domain or "@" not in address:
        print("That is not an email address.")
        return 1
    if domain in MICROSOFT_DOMAINS:
        print("Microsoft does not accept app passwords for Outlook and Hotmail. Use a Gmail address instead,")
        print("and forward LinkedIn's emails to it (Outlook: Settings > Mail > Forwarding).")
        return 1
    imap_host, smtp_host = PROVIDERS.get(domain, ("", ""))
    if not imap_host:
        print("I do not know this provider. For a work or college address hosted by Google, use")
        print("imap.gmail.com and smtp.gmail.com.")
        imap_host = input("IMAP server (reading): ").strip()
        smtp_host = input("SMTP server (sending): ").strip()
    password = getpass.getpass("App password (hidden while you type): ").strip()
    if smtp_host == "smtp.gmail.com":
        password = password.replace(" ", "")  # Google shows it in groups of four.
    account = EmailAccount()
    before = account.path.read_bytes() if account.path.exists() else None
    account.save(address, password, imap_host, smtp_host)
    try:
        account.check()
    except EmailError as exc:
        # Keep the login that worked before, if there was one.
        account.forget() if before is None else account.path.write_bytes(before)
        print(f"It did not work, so nothing was saved. {exc}")
        return 1
    settings.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Connected {address}. The login is stored encrypted on this computer.")
    print(f"To attach your resume to emails, put the file in {settings.UPLOADS_DIR}")
    return 0


def forget_email() -> int:
    print("Deleted. Also remove the app password at your email provider." if EmailAccount().forget() else "No email was connected.")
    return 0


def run(open_browser: bool = False) -> int:
    db = Database()
    db.initialize()
    publishing = PublishingService(db=db)
    try:
        page = ApprovalPageServer(settings.APPROVAL_PORT, db, publishing)
    except OSError as exc:
        print(f"Cannot use port {settings.APPROVAL_PORT}: {exc}. The runner may already be running.")
        return 1
    background = BackgroundService(db, publishing=publishing, emails=page.emails)
    background.scheduler.ensure_defaults()
    threading.Thread(target=page.serve_forever, daemon=True).start()
    logger.info("Runner started. Approval page: %s", settings.approval_url)
    print(f"Approval page: {settings.approval_url}  (press Ctrl+C to stop)")
    if open_browser:
        webbrowser.open(settings.approval_url)
    stop = threading.Event()
    try:
        while True:
            background.tick()
            stop.wait(TICK_SECONDS)
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        page.shutdown()
        page.server_close()
    return 0


def _is_running() -> bool:
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", settings.APPROVAL_PORT)) == 0


def startup_file(platform: str = sys.platform) -> tuple[Path, bytes]:
    """Return the file that starts the runner at sign-in, and its content."""
    python, script = sys.executable, str(ROOT / "runner.py")
    if platform == "win32":
        folder = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup"
        # Window style 0 keeps the console hidden. In VBScript "" is a quote mark.
        text = (
            'Set shell = CreateObject("WScript.Shell")\r\n'
            f'shell.CurrentDirectory = "{ROOT}"\r\n'
            f'shell.Run """{python}"" ""{script}"" run", 0, False\r\n'
        )
        return folder / f"{APP_ID}.vbs", text.encode("utf-16")
    if platform == "darwin":
        data = {
            "Label": APP_ID,
            "ProgramArguments": [python, script, "run"],
            "WorkingDirectory": str(ROOT),
            "RunAtLoad": True,
            "KeepAlive": {"SuccessfulExit": False},
        }
        return Path.home() / f"Library/LaunchAgents/{APP_ID}.plist", plistlib.dumps(data)

    def quote(value: str) -> str:
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"'

    text = (
        "[Unit]\nDescription=LinkedIn assistant runner\n\n"
        f"[Service]\nExecStart={quote(python)} {quote(script)} run\nRestart=on-failure\nRestartSec=30\n\n"
        "[Install]\nWantedBy=default.target\n"
    )
    return Path.home() / f".config/systemd/user/{APP_ID}.service", text.encode("utf-8")


def _start_stop_command(path: Path, start: bool) -> list[str] | None:
    if sys.platform == "win32":
        return ["wscript.exe", str(path)] if start else None
    if sys.platform == "darwin":
        return ["launchctl", "load" if start else "unload", "-w", str(path)]
    return ["systemctl", "--user", "enable" if start else "disable", "--now", path.name]


def install() -> int:
    if not ApprovalAuthority().is_configured():
        print("Set your PIN first: python runner.py set-pin")
        return 1
    path, content = startup_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    print(f"The runner will start when you sign in. Startup file: {path}")
    if _is_running():
        print("It is already running, so nothing was started now.")
        return 0
    try:
        subprocess.run(_start_stop_command(path, True), check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"Could not start it now ({exc}). Run: python runner.py run")
        return 1
    print(f"Started. Approval page: {settings.approval_url}")
    return 0


def uninstall() -> int:
    path, _ = startup_file()
    if not path.exists():
        print("It was not installed.")
        return 0
    command = _start_stop_command(path, False)
    if command:
        subprocess.run(command, check=False)
    path.unlink()
    print("Removed. It will no longer start when you sign in.")
    if sys.platform == "win32":
        print("If it is running now, it stops when you sign out.")
    return 0


def status() -> int:
    token = TokenManager().get_token_metadata()
    if not token["has_token"]:
        login = "no usable login. Sign in to LinkedIn through Claude (oauth_authorize_url)."
        if settings.TOKEN_STORAGE_PATH.exists():
            login = (
                "there is a saved login but this program cannot read it. If "
                "LINKEDIN_TOKEN_ENCRYPTION_KEY is set in Claude's settings, set it for this computer too."
            )
    elif token["is_expired"]:
        login = "expired. Sign in to LinkedIn again."
    else:
        login = f"works, {token['days_remaining']} days left"
    print(f"PIN:            {'set' if ApprovalAuthority().is_configured() else 'not set (python runner.py set-pin)'}")
    print(f"Runner:         {'running, ' + settings.approval_url if _is_running() else 'not running'}")
    print(f"Starts by itself: {'yes' if startup_file()[0].exists() else 'no (python runner.py install)'}")
    print(f"LinkedIn login: {login}")
    address = EmailAccount().address
    print(f"Email:          {address or 'not connected (python runner.py connect-email)'}")
    print(f"Time zone:      {settings.USER_TIMEZONE}")
    return 0


def import_archive(path: str) -> int:
    db = Database()
    db.initialize()
    result = LinkedInImportService(db).import_archive(path)
    for key, value in result.items():
        if key not in {"success", "status"}:
            print(f"{key}: {value}")
    return 0 if result["success"] else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Background runner for the LinkedIn assistant.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("set-pin", help="choose or change the approval PIN")
    run_parser = commands.add_parser("run", help="start the runner in this window")
    run_parser.add_argument("--open", action="store_true", help="also open the approval page")
    commands.add_parser("install", help="start the runner whenever you sign in")
    commands.add_parser("uninstall", help="undo install")
    commands.add_parser("status", help="show what is set up")
    commands.add_parser("connect-email", help="connect your mailbox")
    commands.add_parser("forget-email", help="delete the saved mailbox login")
    commands.add_parser("import", help="import a LinkedIn data archive").add_argument("path")
    args = parser.parse_args()
    if args.command == "set-pin":
        return set_pin()
    if args.command == "run":
        return run(args.open)
    if args.command == "import":
        return import_archive(args.path)
    if args.command == "connect-email":
        return connect_email()
    if args.command == "forget-email":
        return forget_email()
    return {"install": install, "uninstall": uninstall, "status": status}[args.command]()


if __name__ == "__main__":
    sys.exit(main())
