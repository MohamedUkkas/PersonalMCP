from __future__ import annotations
import sys
from pathlib import Path

# Add src to sys.path
src_path = Path(__file__).resolve().parent / "src"
sys.path.insert(0, str(src_path))
for p in src_path.iterdir():
    if p.is_dir():
        sys.path.insert(0, str(p))

from database import Database
from services.application_service import ApplicationService
from services.networking_service import NetworkingService
from services.ai_service import AIService
from auth.oauth import LinkedInOAuth
from auth.token_manager import TokenManager

def main():
    print("Initializing local database...")
    db = Database("./data/test_local.db")
    db.initialize()

    print("\nTesting Application Service...")
    app_svc = ApplicationService(db)
    app_id = app_svc.create_application({
        "company": "Tech Corp",
        "job_title": "Senior Python Engineer",
        "status": "Applied",
        "notes": "Applied via local MCP test"
    })
    print(f"Saved application ID: {app_id}")
    apps = db.list_applications()
    print(f"Total applications in local DB: {len(apps)}")

    print("\nTesting Networking Service (Connection Notes)...")
    net_svc = NetworkingService(db)
    note_id = net_svc.add_note(
        profile_urn="urn:li:person:123456",
        name="Jane Doe",
        headline="Staff Engineer at Tech Corp",
        notes="Met at local Python meetup"
    )
    print(f"Saved connection note ID: {note_id}")
    notes = db.list_connection_notes()
    print(f"Total connection notes in local DB: {len(notes)}")

    print("\nTesting AI Service (Graceful Fallback / Stub)...")
    ai_svc = AIService()
    ai_response = ai_svc.generate("Draft a short professional intro message for a software engineer.")
    print(f"AI Response / Fallback: {ai_response}")

    print("\nTesting OAuth & Token Manager status...")
    oauth = LinkedInOAuth()
    token_mgr = TokenManager("./data/test_tokens.enc")
    print(f"OAuth Configured: {oauth.is_configured()}")
    print(f"Authenticated: {token_mgr.is_authenticated()}")

    print("\nAll local tests completed successfully!")

if __name__ == "__main__":
    main()
