"""SQLite database operations for the LinkedIn MCP Server.

Handles persisted state for:
  - job applications (save/track/update)
  - saved jobs
  - connection notes
  - content drafts
  - audit logs (security-relevant events)
  - scheduled workflow tasks
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from config import settings
from logger import logger


class Database:
    """Wrapper around a SQLite connection with helper methods.

    Thread-safe: each thread gets its own SQLite connection via
    :class:`threading.local`, so MCP tools dispatched on different threads
    never share a connection object.
    """

    def __init__(self, db_path: Optional[str | Path] = None) -> None:
        self.db_path = Path(db_path or settings.DATABASE_URL)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()

    @property
    def connection(self) -> sqlite3.Connection:
        conn = getattr(self._local, "connection", None)
        if conn is None:
            conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            conn.row_factory = sqlite3.Row
            self._local.connection = conn
        return conn

    def close(self) -> None:
        conn = getattr(self._local, "connection", None)
        if conn is not None:
            conn.close()
            self._local.connection = None

    def initialize(self) -> None:
        """Create all required tables if they do not exist."""
        cur = self.connection.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS job_applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_title TEXT NOT NULL,
                company TEXT NOT NULL,
                job_url TEXT,
                application_date TEXT,
                status TEXT DEFAULT 'saved',
                contact_name TEXT,
                contact_email TEXT,
                notes TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS saved_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_title TEXT NOT NULL,
                company TEXT NOT NULL,
                location TEXT,
                job_url TEXT,
                job_urn TEXT,
                description TEXT,
                experience_level TEXT,
                salary_min INTEGER,
                salary_max INTEGER,
                is_remote INTEGER DEFAULT 0,
                saved_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS connection_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_urn TEXT NOT NULL,
                name TEXT,
                headline TEXT,
                connection_status TEXT DEFAULT 'pending',
                notes TEXT,
                last_contacted TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS content_drafts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT,
                content_type TEXT NOT NULL,
                content TEXT NOT NULL,
                status TEXT DEFAULT 'draft',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                published_at TEXT
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                actor TEXT DEFAULT 'user',
                details TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS scheduled_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_name TEXT NOT NULL,
                cron_expression TEXT,
                next_run TEXT,
                payload TEXT,
                enabled INTEGER DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS network_contacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                role TEXT,
                company TEXT NOT NULL,
                city TEXT,
                linkedin_url TEXT,
                shared_context TEXT,
                stage TEXT NOT NULL DEFAULT 'researched',
                relationship_score INTEGER DEFAULT 10,
                last_touch_at TEXT,
                next_followup_date TEXT,
                notes TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS network_touchpoints (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                contact_id INTEGER NOT NULL,
                touch_type TEXT NOT NULL,
                direction TEXT NOT NULL DEFAULT 'outbound',
                message TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft',
                created_at TEXT NOT NULL,
                FOREIGN KEY (contact_id) REFERENCES network_contacts (id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS companies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                domain TEXT,
                industry TEXT,
                city TEXT,
                career_url TEXT,
                products TEXT,
                tech_stack TEXT,
                summary TEXT,
                source_url TEXT,
                relevance_score INTEGER DEFAULT 0,
                discovered_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS discovered_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                company TEXT NOT NULL,
                location TEXT,
                is_remote INTEGER DEFAULT 0,
                source TEXT NOT NULL,
                source_url TEXT,
                external_id TEXT,
                description TEXT,
                requirements TEXT,
                deadline TEXT,
                relevance_score INTEGER DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'discovered',
                evidence_json TEXT,
                discovered_at TEXT NOT NULL,
                verified_at TEXT,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS profile_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT NOT NULL,
                urn TEXT,
                name TEXT,
                email TEXT,
                headline TEXT,
                about TEXT,
                skills_json TEXT,
                experience_json TEXT,
                raw_json TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS published_posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                draft_id INTEGER,
                linkedin_post_urn TEXT,
                content TEXT NOT NULL,
                content_hash TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'awaiting_approval',
                approval_id TEXT,
                verified INTEGER DEFAULT 0,
                verification_details TEXT,
                published_at TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS post_edits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                draft_id INTEGER,
                linkedin_post_urn TEXT NOT NULL,
                content TEXT NOT NULL,
                content_hash TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'awaiting_approval',
                approval_id TEXT,
                verified INTEGER DEFAULT 0,
                verification_details TEXT,
                edited_at TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS analytics_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                metric_type TEXT NOT NULL,
                period TEXT,
                source TEXT NOT NULL,
                metrics_json TEXT NOT NULL,
                notes TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS approvals (
                action_id TEXT PRIMARY KEY,
                level INTEGER NOT NULL,
                action_type TEXT NOT NULL,
                target TEXT NOT NULL,
                content_json TEXT NOT NULL,
                content_hash TEXT NOT NULL,
                source_info TEXT,
                expected_result TEXT,
                risks TEXT,
                permission_status TEXT,
                status TEXT NOT NULL DEFAULT 'awaiting_approval',
                decision_notes TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                decided_at TEXT
            );

            CREATE TABLE IF NOT EXISTS workflows (
                id TEXT PRIMARY KEY,
                goal TEXT NOT NULL,
                intent TEXT NOT NULL,
                plan_json TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'researching',
                result_json TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS workflow_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workflow_id TEXT NOT NULL,
                step_index INTEGER NOT NULL,
                task_name TEXT NOT NULL,
                tool_name TEXT,
                approval_level INTEGER DEFAULT 1,
                status TEXT NOT NULL DEFAULT 'pending',
                payload_json TEXT,
                output_json TEXT,
                attempts INTEGER DEFAULT 0,
                max_attempts INTEGER DEFAULT 2,
                error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (workflow_id) REFERENCES workflows (id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS source_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entity_type TEXT NOT NULL,
                entity_id TEXT,
                source_name TEXT NOT NULL,
                source_url TEXT,
                evidence_snippet TEXT,
                http_status INTEGER,
                verified_at TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_preferences (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS integration_permissions (
                capability TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                required_scope TEXT,
                notes TEXT,
                last_checked_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                severity TEXT NOT NULL DEFAULT 'info',
                category TEXT NOT NULL,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                is_read INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                business_name TEXT NOT NULL,
                decision_maker TEXT,
                role TEXT,
                city TEXT,
                industry TEXT,
                tech_needs TEXT,
                website TEXT,
                public_contact TEXT,
                qualification_score INTEGER DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'discovered',
                notes TEXT,
                source_url TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS linkedin_connections (
                url TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                company TEXT,
                position TEXT,
                connected_on TEXT,
                imported_at TEXT NOT NULL,
                company_as_of TEXT
            );

            CREATE TABLE IF NOT EXISTS linkedin_messages (
                message_key TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                sender TEXT,
                sender_url TEXT,
                recipients TEXT,
                sent_at TEXT,
                content TEXT,
                is_mine INTEGER NOT NULL DEFAULT 0,
                imported_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS inbox_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_key TEXT NOT NULL UNIQUE,
                source TEXT NOT NULL,
                kind TEXT NOT NULL,
                person TEXT,
                from_address TEXT,
                subject TEXT,
                body TEXT,
                link TEXT,
                message_id TEXT,
                action_id TEXT,
                received_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS email_sends (
                action_id TEXT NOT NULL,
                step INTEGER NOT NULL,
                to_address TEXT NOT NULL,
                message_id TEXT NOT NULL,
                status TEXT NOT NULL,
                at TEXT NOT NULL,
                PRIMARY KEY (action_id, step)
            );
            """
        )
        self._add_column("approvals", "signature", "TEXT")
        self.connection.commit()
        logger.info("Database initialized at %s", self.db_path)

    def _add_column(self, table: str, column: str, column_type: str) -> None:
        """Add a column to a table created by an older version, if missing."""
        cur = self.connection.cursor()
        columns = {row["name"] for row in cur.execute(f"PRAGMA table_info({table})")}
        if column in columns:
            return
        try:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {column_type}")
        except sqlite3.OperationalError as exc:
            # The server and the runner may start at the same moment.
            if "duplicate column" not in str(exc):
                raise

    # ------------------------------------------------------------------
    # Application helpers
    # ------------------------------------------------------------------
    def save_application(self, data: dict[str, Any]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO job_applications
                (job_title, company, job_url, application_date, status,
                 contact_name, contact_email, notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["job_title"],
                data["company"],
                data.get("job_url"),
                data.get("application_date"),
                data.get("status", "saved"),
                data.get("contact_name"),
                data.get("contact_email"),
                data.get("notes"),
                now,
                now,
            ),
        )
        self.connection.commit()
        app_id = cur.lastrowid
        self._audit("application_saved", "user", {"id": app_id, "job_title": data["job_title"]})
        return app_id

    def get_application(self, app_id: int) -> Optional[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute(
            "SELECT * FROM job_applications WHERE id = ?",
            (app_id,),
        )
        row = cur.fetchone()
        return dict(row) if row else None

    def list_applications(self) -> list[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute(
            "SELECT * FROM job_applications ORDER BY updated_at DESC"
        )
        return [dict(row) for row in cur.fetchall()]

    def update_application_status(
        self, app_id: int, status: str
    ) -> Optional[dict[str, Any]]:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            "UPDATE job_applications SET status = ?, updated_at = ? WHERE id = ?",
            (status, now, app_id),
        )
        self.connection.commit()
        if cur.rowcount == 0:
            return None
        self._audit("application_status_updated", "user", {"id": app_id, "status": status})
        return self.get_application(app_id)

    def delete_application(self, app_id: int) -> bool:
        cur = self.connection.cursor()
        cur.execute("DELETE FROM job_applications WHERE id = ?", (app_id,))
        self.connection.commit()
        return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Saved jobs helpers
    # ------------------------------------------------------------------
    def save_job(self, data: dict[str, Any]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO saved_jobs
                (job_title, company, location, job_url, job_urn, description,
                 experience_level, salary_min, salary_max, is_remote, saved_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["job_title"],
                data["company"],
                data.get("location"),
                data.get("job_url"),
                data.get("job_urn"),
                data.get("description"),
                data.get("experience_level"),
                data.get("salary_min"),
                data.get("salary_max"),
                1 if data.get("is_remote") else 0,
                now,
            ),
        )
        self.connection.commit()
        job_id = cur.lastrowid
        self._audit("job_saved", "user", {"id": job_id, "job_title": data["job_title"]})
        return job_id

    def list_saved_jobs(self) -> list[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute(
            "SELECT * FROM saved_jobs ORDER BY saved_at DESC"
        )
        return [dict(row) for row in cur.fetchall()]

    def delete_saved_job(self, job_id: int) -> bool:
        cur = self.connection.cursor()
        cur.execute("DELETE FROM saved_jobs WHERE id = ?", (job_id,))
        self.connection.commit()
        return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Connection notes helpers
    # ------------------------------------------------------------------
    def save_connection_note(self, data: dict[str, Any]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO connection_notes
                (profile_urn, name, headline, connection_status, notes,
                 last_contacted, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["profile_urn"],
                data.get("name"),
                data.get("headline"),
                data.get("connection_status", "pending"),
                data.get("notes"),
                data.get("last_contacted"),
                now,
                now,
            ),
        )
        self.connection.commit()
        note_id = cur.lastrowid
        self._audit("connection_note_saved", "user", {"id": note_id, "profile_urn": data["profile_urn"]})
        return note_id

    def list_connection_notes(self) -> list[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute(
            "SELECT * FROM connection_notes ORDER BY updated_at DESC"
        )
        return [dict(row) for row in cur.fetchall()]

    # ------------------------------------------------------------------
    # Content draft helpers
    # ------------------------------------------------------------------
    def save_content_draft(self, data: dict[str, Any]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO content_drafts
                (title, content_type, content, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                data.get("title"),
                data["content_type"],
                data["content"],
                data.get("status", "draft"),
                now,
                now,
            ),
        )
        self.connection.commit()
        draft_id = cur.lastrowid
        self._audit("content_draft_saved", "user", {"id": draft_id, "content_type": data["content_type"]})
        return draft_id

    def list_content_drafts(self) -> list[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute(
            "SELECT * FROM content_drafts ORDER BY updated_at DESC"
        )
        return [dict(row) for row in cur.fetchall()]

    def mark_content_published(self, draft_id: int) -> bool:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            "UPDATE content_drafts SET status = 'published', published_at = ? WHERE id = ?",
            (now, draft_id),
        )
        self.connection.commit()
        return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Audit logs helpers
    # ------------------------------------------------------------------
    def _audit(self, event_type: str, actor: str, details: Optional[dict[str, Any]] = None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            "INSERT INTO audit_logs (event_type, actor, details, created_at) VALUES (?, ?, ?, ?)",
            (event_type, actor, json.dumps(details) if details else None, now),
        )
        self.connection.commit()

    def list_audit_logs(self, limit: int = 100) -> list[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute(
            "SELECT * FROM audit_logs ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
        return [dict(row) for row in cur.fetchall()]

    # ------------------------------------------------------------------
    # Scheduled tasks helpers
    # ------------------------------------------------------------------
    def save_scheduled_task(self, data: dict[str, Any]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO scheduled_tasks
                (task_name, cron_expression, next_run, payload, enabled, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                data["task_name"],
                data.get("cron_expression"),
                data.get("next_run"),
                json.dumps(data.get("payload")) if data.get("payload") else None,
                1 if data.get("enabled", True) else 0,
                now,
            ),
        )
        self.connection.commit()
        return cur.lastrowid

    def list_scheduled_tasks(self) -> list[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute(
            "SELECT * FROM scheduled_tasks ORDER BY created_at DESC"
        )
        return [dict(row) for row in cur.fetchall()]

    def update_scheduled_task(self, task_id: int, updates: dict[str, Any]) -> bool:
        cols: dict[str, Any] = {}
        for key in ("cron_expression", "next_run"):
            if key in updates:
                cols[key] = updates[key]
        if "enabled" in updates:
            cols["enabled"] = 1 if updates["enabled"] else 0
        if "payload" in updates:
            cols["payload"] = json.dumps(updates["payload"]) if updates["payload"] else None
        if not cols:
            return False
        assign = ", ".join(f"{k} = ?" for k in cols)
        cur = self.connection.cursor()
        cur.execute(f"UPDATE scheduled_tasks SET {assign} WHERE id = ?", [*cols.values(), int(task_id)])
        self.connection.commit()
        return cur.rowcount > 0

    def claim_scheduled_task(
        self, task_id: int, expected_next_run: Optional[str], new_next_run: str
    ) -> bool:
        """Move a due task to its next run. True for only one caller per run."""
        cur = self.connection.cursor()
        cur.execute(
            "UPDATE scheduled_tasks SET next_run = ? WHERE id = ? AND enabled = 1 AND next_run IS ?",
            (new_next_run, int(task_id), expected_next_run),
        )
        self.connection.commit()
        return cur.rowcount == 1

    def delete_scheduled_task(self, task_id: int) -> bool:
        cur = self.connection.cursor()
        cur.execute("DELETE FROM scheduled_tasks WHERE id = ?", (int(task_id),))
        self.connection.commit()
        return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Networking CRM helpers (relationship-first outreach)
    # ------------------------------------------------------------------
    def add_network_contact(self, data: dict[str, Any]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO network_contacts
                (name, role, company, city, linkedin_url, shared_context,
                 stage, relationship_score, last_touch_at, next_followup_date,
                 notes, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["name"].strip(),
                data.get("role"),
                data["company"].strip(),
                data.get("city"),
                data.get("linkedin_url"),
                data.get("shared_context"),
                data.get("stage", "researched"),
                int(data.get("relationship_score", 10)),
                data.get("last_touch_at"),
                data.get("next_followup_date"),
                data.get("notes"),
                now,
                now,
            ),
        )
        self.connection.commit()
        contact_id = cur.lastrowid
        self._audit(
            "network_contact_added",
            "user",
            {"id": contact_id, "name": data["name"], "company": data["company"]},
        )
        return contact_id

    def get_network_contact(self, contact_id: int) -> Optional[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute("SELECT * FROM network_contacts WHERE id = ?", (contact_id,))
        row = cur.fetchone()
        return dict(row) if row else None

    def find_network_contact(self, name: str, company: str) -> Optional[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute(
            "SELECT * FROM network_contacts WHERE LOWER(name) = LOWER(?) AND LOWER(company) = LOWER(?)",
            (name.strip(), company.strip()),
        )
        row = cur.fetchone()
        return dict(row) if row else None

    def list_network_contacts(
        self,
        city: Optional[str] = None,
        stage: Optional[str] = None,
        company: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM network_contacts WHERE 1=1"
        params: list[Any] = []
        if city:
            query += " AND LOWER(city) LIKE LOWER(?)"
            params.append(f"%{city.strip()}%")
        if stage:
            query += " AND LOWER(stage) = LOWER(?)"
            params.append(stage.strip())
        if company:
            query += " AND LOWER(company) LIKE LOWER(?)"
            params.append(f"%{company.strip()}%")
        query += " ORDER BY updated_at DESC, id DESC"
        cur = self.connection.cursor()
        cur.execute(query, params)
        return [dict(row) for row in cur.fetchall()]

    def update_network_contact(self, contact_id: int, updates: dict[str, Any]) -> bool:
        allowed = {
            "name",
            "role",
            "company",
            "city",
            "linkedin_url",
            "shared_context",
            "stage",
            "relationship_score",
            "last_touch_at",
            "next_followup_date",
            "notes",
        }
        fields = {k: v for k, v in updates.items() if k in allowed}
        if not fields:
            return False
        fields["updated_at"] = datetime.now(timezone.utc).isoformat()
        assignments = ", ".join(f"{col} = ?" for col in fields)
        values = [*fields.values(), contact_id]
        cur = self.connection.cursor()
        cur.execute(f"UPDATE network_contacts SET {assignments} WHERE id = ?", values)
        self.connection.commit()
        return cur.rowcount > 0

    def add_network_touchpoint(self, data: dict[str, Any]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO network_touchpoints
                (contact_id, touch_type, direction, message, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                int(data["contact_id"]),
                data["touch_type"],
                data.get("direction", "outbound"),
                data["message"],
                data.get("status", "draft"),
                now,
            ),
        )
        self.connection.commit()
        return cur.lastrowid

    def list_network_touchpoints(self, contact_id: int) -> list[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute(
            "SELECT * FROM network_touchpoints WHERE contact_id = ? ORDER BY id ASC",
            (int(contact_id),),
        )
        return [dict(row) for row in cur.fetchall()]

    def get_network_touchpoint(self, touchpoint_id: int) -> Optional[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute("SELECT * FROM network_touchpoints WHERE id = ?", (int(touchpoint_id),))
        row = cur.fetchone()
        return dict(row) if row else None

    def transition_touchpoint(self, touchpoint_id: int, from_statuses: set[str], to_status: str) -> bool:
        marks = ", ".join("?" for _ in from_statuses)
        cur = self.connection.cursor()
        cur.execute(
            f"UPDATE network_touchpoints SET status = ? WHERE id = ? AND status IN ({marks})",
            [to_status, int(touchpoint_id), *from_statuses],
        )
        self.connection.commit()
        return cur.rowcount == 1

    def list_touchpoints_by_status(self, status: str) -> list[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute(
            """
            SELECT t.*, c.name, c.role, c.company, c.city, c.linkedin_url, c.stage
            FROM network_touchpoints t JOIN network_contacts c ON c.id = t.contact_id
            WHERE t.status = ? ORDER BY t.id ASC
            """,
            (status,),
        )
        return [dict(row) for row in cur.fetchall()]

    def list_due_network_followups(self, as_of_date: str) -> list[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute(
            """
            SELECT * FROM network_contacts
            WHERE stage NOT IN ('paused', 'closed')
              AND next_followup_date IS NOT NULL
              AND next_followup_date <= ?
            ORDER BY next_followup_date ASC, relationship_score DESC
            """,
            (as_of_date,),
        )
        return [dict(row) for row in cur.fetchall()]

    # ------------------------------------------------------------------
    # Data imported from the user's own LinkedIn archive
    # ------------------------------------------------------------------
    def save_linkedin_connections(self, rows: list[dict[str, Any]]) -> int:
        """Insert or refresh connections. A missing company never erases a known one."""
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        before = cur.execute("SELECT COUNT(*) FROM linkedin_connections").fetchone()[0]
        cur.executemany(
            """
            INSERT INTO linkedin_connections
                (url, name, company, position, connected_on, imported_at, company_as_of)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET
                name = excluded.name,
                company = COALESCE(excluded.company, linkedin_connections.company),
                position = COALESCE(excluded.position, linkedin_connections.position),
                connected_on = excluded.connected_on,
                imported_at = excluded.imported_at,
                company_as_of = COALESCE(excluded.company_as_of, linkedin_connections.company_as_of)
            """,
            [
                (
                    r["url"], r["name"], r.get("company"), r.get("position"),
                    r.get("connected_on"), now, now if r.get("company") else None,
                )
                for r in rows
            ],
        )
        self.connection.commit()
        after = cur.execute("SELECT COUNT(*) FROM linkedin_connections").fetchone()[0]
        return after - before

    def search_linkedin_connections(self, query: str = "", limit: int = 25) -> list[dict[str, Any]]:
        like = f"%{query.strip()}%"
        cur = self.connection.cursor()
        cur.execute(
            """
            SELECT * FROM linkedin_connections
            WHERE name LIKE ? OR IFNULL(company, '') LIKE ? OR IFNULL(position, '') LIKE ?
            ORDER BY name LIMIT ?
            """,
            (like, like, like, int(limit)),
        )
        return [dict(row) for row in cur.fetchall()]

    def save_linkedin_messages(self, rows: list[dict[str, Any]]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        before = cur.execute("SELECT COUNT(*) FROM linkedin_messages").fetchone()[0]
        cur.executemany(
            """
            INSERT OR IGNORE INTO linkedin_messages
                (message_key, conversation_id, sender, sender_url, recipients,
                 sent_at, content, is_mine, imported_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r["message_key"], r["conversation_id"], r["sender"], r["sender_url"],
                    r["recipients"], r["sent_at"], r["content"], 1 if r["is_mine"] else 0, now,
                )
                for r in rows
            ],
        )
        self.connection.commit()
        after = cur.execute("SELECT COUNT(*) FROM linkedin_messages").fetchone()[0]
        return after - before

    def list_linkedin_messages(self, conversation_id: Optional[str] = None) -> list[dict[str, Any]]:
        query = "SELECT * FROM linkedin_messages"
        params: list[Any] = []
        if conversation_id:
            query += " WHERE conversation_id = ?"
            params.append(conversation_id)
        query += " ORDER BY sent_at ASC, rowid ASC"
        cur = self.connection.cursor()
        cur.execute(query, params)
        return [dict(row) for row in cur.fetchall()]

    # ------------------------------------------------------------------
    # Mailbox events and sent emails
    # ------------------------------------------------------------------
    def add_inbox_event(self, event: dict[str, Any]) -> bool:
        """Store one event. False if it was already stored."""
        columns = (
            "event_key", "source", "kind", "person", "from_address", "subject",
            "body", "link", "message_id", "action_id", "received_at",
        )
        cur = self.connection.cursor()
        cur.execute(
            f"INSERT OR IGNORE INTO inbox_events ({', '.join(columns)}, created_at) "
            f"VALUES ({', '.join('?' for _ in columns)}, ?)",
            [*(event.get(c) for c in columns), datetime.now(timezone.utc).isoformat()],
        )
        self.connection.commit()
        return cur.rowcount == 1

    def list_inbox_events(
        self,
        *,
        source: Optional[str] = None,
        kind: Optional[str] = None,
        since: Optional[str] = None,
        action_id: Optional[str] = None,
        text: Optional[str] = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        query, params = "SELECT * FROM inbox_events WHERE 1=1", []
        for column, value in (("source", source), ("kind", kind), ("action_id", action_id)):
            if value:
                query += f" AND {column} = ?"
                params.append(value)
        if since:
            query += " AND received_at >= ?"
            params.append(since)
        if text:
            query += " AND (instr(lower(coalesce(person, '')), ?) OR instr(lower(coalesce(subject, '')), ?))"
            params += [text.lower(), text.lower()]
        cur = self.connection.cursor()
        cur.execute(query + " ORDER BY received_at DESC LIMIT ?", [*params, limit])
        return [dict(row) for row in cur.fetchall()]

    def get_inbox_event(self, event_id: int) -> Optional[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute("SELECT * FROM inbox_events WHERE id = ?", (event_id,))
        row = cur.fetchone()
        return dict(row) if row else None

    def claim_email_send(self, action_id: str, step: int, to_address: str, message_id: str) -> bool:
        """Reserve one email. Only one process can get True for the same step."""
        cur = self.connection.cursor()
        cur.execute(
            "INSERT OR IGNORE INTO email_sends VALUES (?, ?, ?, ?, 'sending', ?)",
            (action_id, step, to_address, message_id, datetime.now(timezone.utc).isoformat()),
        )
        self.connection.commit()
        return cur.rowcount == 1

    def finish_email_send(self, action_id: str, step: int, status: Optional[str]) -> None:
        """Set the result. None releases the step, because nothing was sent."""
        cur = self.connection.cursor()
        if status is None:
            cur.execute("DELETE FROM email_sends WHERE action_id = ? AND step = ?", (action_id, step))
        else:
            cur.execute(
                "UPDATE email_sends SET status = ?, at = ? WHERE action_id = ? AND step = ?",
                (status, datetime.now(timezone.utc).isoformat(), action_id, step),
            )
        self.connection.commit()

    def list_email_sends(self, action_id: Optional[str] = None) -> list[dict[str, Any]]:
        cur = self.connection.cursor()
        if action_id:
            cur.execute("SELECT * FROM email_sends WHERE action_id = ? ORDER BY step", (action_id,))
        else:
            cur.execute("SELECT * FROM email_sends ORDER BY at DESC")
        return [dict(row) for row in cur.fetchall()]

    # ------------------------------------------------------------------
    # Companies & intelligence helpers
    # ------------------------------------------------------------------
    def upsert_company(self, data: dict[str, Any]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            "SELECT id FROM companies WHERE LOWER(name) = LOWER(?)",
            (data["name"].strip(),),
        )
        existing = cur.fetchone()
        if existing:
            cid = int(existing["id"])
            allowed = (
                "domain", "industry", "city", "career_url", "products",
                "tech_stack", "summary", "source_url", "relevance_score",
            )
            updates = {k: data[k] for k in allowed if k in data and data[k] is not None}
            if updates:
                updates["updated_at"] = now
                assign = ", ".join(f"{k} = ?" for k in updates)
                cur.execute(
                    f"UPDATE companies SET {assign} WHERE id = ?",
                    [*updates.values(), cid],
                )
                self.connection.commit()
            return cid
        cur.execute(
            """
            INSERT INTO companies
                (name, domain, industry, city, career_url, products, tech_stack,
                 summary, source_url, relevance_score, discovered_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["name"].strip(),
                data.get("domain"),
                data.get("industry"),
                data.get("city"),
                data.get("career_url"),
                data.get("products"),
                data.get("tech_stack"),
                data.get("summary"),
                data.get("source_url"),
                int(data.get("relevance_score", 0)),
                now,
                now,
            ),
        )
        self.connection.commit()
        return cur.lastrowid

    def list_companies(self, city: Optional[str] = None, limit: int = 100) -> list[dict[str, Any]]:
        query = "SELECT * FROM companies WHERE 1=1"
        params: list[Any] = []
        if city:
            query += " AND LOWER(city) LIKE LOWER(?)"
            params.append(f"%{city.strip()}%")
        query += " ORDER BY relevance_score DESC, updated_at DESC LIMIT ?"
        params.append(limit)
        cur = self.connection.cursor()
        cur.execute(query, params)
        return [dict(row) for row in cur.fetchall()]

    # ------------------------------------------------------------------
    # Discovered jobs helpers (verified public sources)
    # ------------------------------------------------------------------
    def upsert_discovered_job(self, data: dict[str, Any]) -> tuple[int, bool]:
        """Insert or update a discovered job. Returns (job_id, created)."""
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        existing = None
        if data.get("source_url"):
            cur.execute(
                "SELECT id FROM discovered_jobs WHERE source_url = ?",
                (data["source_url"],),
            )
            existing = cur.fetchone()
        if not existing:
            cur.execute(
                "SELECT id FROM discovered_jobs WHERE LOWER(title) = LOWER(?) AND LOWER(company) = LOWER(?)",
                (data["title"].strip(), data["company"].strip()),
            )
            existing = cur.fetchone()

        evidence_json = (
            json.dumps(data["evidence"]) if isinstance(data.get("evidence"), (dict, list)) else data.get("evidence_json")
        )
        if existing:
            jid = int(existing["id"])
            cur.execute(
                """
                UPDATE discovered_jobs
                SET location = COALESCE(?, location),
                    relevance_score = MAX(relevance_score, ?),
                    verified_at = COALESCE(?, verified_at),
                    evidence_json = COALESCE(?, evidence_json),
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    data.get("location"),
                    int(data.get("relevance_score", 0)),
                    data.get("verified_at"),
                    evidence_json,
                    now,
                    jid,
                ),
            )
            self.connection.commit()
            return jid, False

        cur.execute(
            """
            INSERT INTO discovered_jobs
                (title, company, location, is_remote, source, source_url, external_id,
                 description, requirements, deadline, relevance_score, status,
                 evidence_json, discovered_at, verified_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["title"].strip(),
                data["company"].strip(),
                data.get("location"),
                1 if data.get("is_remote") else 0,
                data.get("source", "public_api"),
                data.get("source_url"),
                str(data["external_id"]) if data.get("external_id") is not None else None,
                data.get("description"),
                data.get("requirements"),
                data.get("deadline"),
                int(data.get("relevance_score", 0)),
                data.get("status", "discovered"),
                evidence_json,
                now,
                data.get("verified_at"),
                now,
            ),
        )
        self.connection.commit()
        return cur.lastrowid, True

    def list_discovered_jobs(
        self,
        status: Optional[str] = None,
        min_score: int = 0,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM discovered_jobs WHERE relevance_score >= ?"
        params: list[Any] = [int(min_score)]
        if status:
            query += " AND LOWER(status) = LOWER(?)"
            params.append(status.strip())
        query += " ORDER BY relevance_score DESC, updated_at DESC LIMIT ?"
        params.append(limit)
        cur = self.connection.cursor()
        cur.execute(query, params)
        return [dict(row) for row in cur.fetchall()]

    # ------------------------------------------------------------------
    # Profile snapshots & user preferences
    # ------------------------------------------------------------------
    def save_profile_snapshot(self, data: dict[str, Any]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO profile_snapshots
                (source, urn, name, email, headline, about, skills_json,
                 experience_json, raw_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data.get("source", "linkedin_userinfo"),
                data.get("urn"),
                data.get("name"),
                data.get("email"),
                data.get("headline"),
                data.get("about"),
                json.dumps(data.get("skills")) if data.get("skills") is not None else None,
                json.dumps(data.get("experience")) if data.get("experience") is not None else None,
                json.dumps(data.get("raw")) if data.get("raw") is not None else None,
                now,
            ),
        )
        self.connection.commit()
        return cur.lastrowid

    def list_profile_snapshots(self, limit: int = 20) -> list[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute("SELECT * FROM profile_snapshots ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(row) for row in cur.fetchall()]

    def set_preference(self, key: str, value: Any) -> None:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO user_preferences (key, value_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
            """,
            (key, json.dumps(value), now),
        )
        self.connection.commit()

    def get_preference(self, key: str, default: Any = None) -> Any:
        cur = self.connection.cursor()
        cur.execute("SELECT value_json FROM user_preferences WHERE key = ?", (key,))
        row = cur.fetchone()
        return json.loads(row["value_json"]) if row else default

    def list_preferences(self) -> dict[str, Any]:
        cur = self.connection.cursor()
        cur.execute("SELECT key, value_json FROM user_preferences ORDER BY key")
        return {row["key"]: json.loads(row["value_json"]) for row in cur.fetchall()}

    # ------------------------------------------------------------------
    # Approvals (content-bound Level 1-4)
    # ------------------------------------------------------------------
    def save_approval(self, record: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO approvals
                (action_id, level, action_type, target, content_json, content_hash,
                 source_info, expected_result, risks, permission_status, status,
                 decision_notes, created_at, updated_at, decided_at, signature)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(action_id) DO UPDATE SET
                content_json = excluded.content_json,
                content_hash = excluded.content_hash,
                status = excluded.status,
                decision_notes = excluded.decision_notes,
                updated_at = excluded.updated_at,
                decided_at = excluded.decided_at,
                signature = excluded.signature
            """,
            (
                record["action_id"],
                int(record["level"]),
                record["action_type"],
                record["target"],
                json.dumps(record["content"], sort_keys=True),
                record["content_hash"],
                record.get("source_info"),
                record.get("expected_result"),
                record.get("risks"),
                record.get("permission_status"),
                record.get("status", "awaiting_approval"),
                record.get("decision_notes"),
                record.get("created_at", now),
                now,
                record.get("decided_at"),
                record.get("signature"),
            ),
        )
        self.connection.commit()

    def transition_approval(
        self,
        action_id: str,
        from_statuses: set[str],
        to_status: str,
        updates: Optional[dict[str, Any]] = None,
        expected_hash: Optional[str] = None,
    ) -> bool:
        """Change status only if the current status is one of ``from_statuses``.

        This is a single UPDATE, so when the server and the runner race for the
        same action exactly one of them gets True.
        """
        cols: dict[str, Any] = {"status": to_status, "updated_at": datetime.now(timezone.utc).isoformat()}
        for key in ("decision_notes", "decided_at", "signature", "content_json", "content_hash"):
            if updates and key in updates:
                cols[key] = updates[key]
        assign = ", ".join(f"{k} = ?" for k in cols)
        marks = ", ".join("?" for _ in from_statuses)
        query = f"UPDATE approvals SET {assign} WHERE action_id = ? AND status IN ({marks})"
        params = [*cols.values(), action_id, *from_statuses]
        if expected_hash is not None:
            query += " AND content_hash = ?"
            params.append(expected_hash)
        cur = self.connection.cursor()
        cur.execute(query, params)
        self.connection.commit()
        return cur.rowcount == 1

    def get_approval(self, action_id: str) -> Optional[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute("SELECT * FROM approvals WHERE action_id = ?", (action_id,))
        row = cur.fetchone()
        if not row:
            return None
        d = dict(row)
        d["content"] = json.loads(d["content_json"])
        return d

    def list_approvals(self, status: Optional[str] = None, limit: int = 50) -> list[dict[str, Any]]:
        query = "SELECT * FROM approvals WHERE 1=1"
        params: list[Any] = []
        if status:
            query += " AND LOWER(status) = LOWER(?)"
            params.append(status.strip())
        query += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        cur = self.connection.cursor()
        cur.execute(query, params)
        rows = []
        for row in cur.fetchall():
            d = dict(row)
            d["content"] = json.loads(d["content_json"])
            rows.append(d)
        return rows

    # ------------------------------------------------------------------
    # Workflows & tasks
    # ------------------------------------------------------------------
    def save_workflow(self, data: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO workflows (id, goal, intent, plan_json, status, result_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                status = excluded.status,
                plan_json = excluded.plan_json,
                result_json = excluded.result_json,
                updated_at = excluded.updated_at
            """,
            (
                data["id"],
                data["goal"],
                data["intent"],
                json.dumps(data.get("plan", [])),
                data.get("status", "researching"),
                json.dumps(data.get("result")) if data.get("result") is not None else None,
                data.get("created_at", now),
                now,
            ),
        )
        self.connection.commit()

    def get_workflow(self, workflow_id: str) -> Optional[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute("SELECT * FROM workflows WHERE id = ?", (workflow_id,))
        row = cur.fetchone()
        if not row:
            return None
        wf = dict(row)
        wf["plan"] = json.loads(wf["plan_json"])
        wf["result"] = json.loads(wf["result_json"]) if wf["result_json"] else None
        cur.execute(
            "SELECT * FROM workflow_tasks WHERE workflow_id = ? ORDER BY step_index ASC, id ASC",
            (workflow_id,),
        )
        tasks = []
        for tr in cur.fetchall():
            td = dict(tr)
            td["payload"] = json.loads(td["payload_json"]) if td["payload_json"] else None
            td["output"] = json.loads(td["output_json"]) if td["output_json"] else None
            tasks.append(td)
        wf["tasks"] = tasks
        return wf

    def list_workflows(self, limit: int = 30) -> list[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute("SELECT * FROM workflows ORDER BY updated_at DESC LIMIT ?", (limit,))
        out = []
        for row in cur.fetchall():
            d = dict(row)
            d["plan"] = json.loads(d["plan_json"])
            d["result"] = json.loads(d["result_json"]) if d["result_json"] else None
            out.append(d)
        return out

    def add_workflow_task(self, data: dict[str, Any]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO workflow_tasks
                (workflow_id, step_index, task_name, tool_name, approval_level,
                 status, payload_json, output_json, attempts, max_attempts, error,
                 created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["workflow_id"],
                int(data["step_index"]),
                data["task_name"],
                data.get("tool_name"),
                int(data.get("approval_level", 1)),
                data.get("status", "pending"),
                json.dumps(data.get("payload")) if data.get("payload") is not None else None,
                json.dumps(data.get("output")) if data.get("output") is not None else None,
                int(data.get("attempts", 0)),
                int(data.get("max_attempts", 2)),
                data.get("error"),
                now,
                now,
            ),
        )
        self.connection.commit()
        return cur.lastrowid

    def update_workflow_task(self, task_id: int, updates: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        cols = {}
        for k in ("status", "attempts", "error"):
            if k in updates:
                cols[k] = updates[k]
        if "output" in updates:
            cols["output_json"] = json.dumps(updates["output"]) if updates["output"] is not None else None
        cols["updated_at"] = now
        assign = ", ".join(f"{k} = ?" for k in cols)
        cur = self.connection.cursor()
        cur.execute(f"UPDATE workflow_tasks SET {assign} WHERE id = ?", [*cols.values(), int(task_id)])
        self.connection.commit()

    # ------------------------------------------------------------------
    # Published posts, analytics, sources, permissions, notifications, leads
    # ------------------------------------------------------------------
    def save_published_post(self, data: dict[str, Any]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO published_posts
                (draft_id, linkedin_post_urn, content, content_hash, status,
                 approval_id, verified, verification_details, published_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data.get("draft_id"),
                data.get("linkedin_post_urn"),
                data["content"],
                data["content_hash"],
                data.get("status", "awaiting_approval"),
                data.get("approval_id"),
                1 if data.get("verified") else 0,
                data.get("verification_details"),
                data.get("published_at"),
                now,
            ),
        )
        self.connection.commit()
        return cur.lastrowid

    def list_published_posts(self, limit: int = 50) -> list[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute("SELECT * FROM published_posts ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(row) for row in cur.fetchall()]

    def save_post_edit(self, data: dict[str, Any]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO post_edits
                (draft_id, linkedin_post_urn, content, content_hash, status,
                 approval_id, verified, verification_details, edited_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data.get("draft_id"),
                data.get("linkedin_post_urn"),
                data["content"],
                data["content_hash"],
                data.get("status", "awaiting_approval"),
                data.get("approval_id"),
                1 if data.get("verified") else 0,
                data.get("verification_details"),
                data.get("edited_at"),
                now,
            ),
        )
        self.connection.commit()
        return cur.lastrowid

    def list_post_edits(self, limit: int = 50) -> list[dict[str, Any]]:
        cur = self.connection.cursor()
        cur.execute("SELECT * FROM post_edits ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(row) for row in cur.fetchall()]

    def save_analytics_snapshot(self, data: dict[str, Any]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO analytics_snapshots
                (metric_type, period, source, metrics_json, notes, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                data["metric_type"],
                data.get("period"),
                data.get("source", "local_db"),
                json.dumps(data.get("metrics", {})),
                data.get("notes"),
                now,
            ),
        )
        self.connection.commit()
        return cur.lastrowid

    def add_source_record(self, data: dict[str, Any]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO source_records
                (entity_type, entity_id, source_name, source_url, evidence_snippet,
                 http_status, verified_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["entity_type"],
                str(data["entity_id"]) if data.get("entity_id") is not None else None,
                data["source_name"],
                data.get("source_url"),
                data.get("evidence_snippet"),
                data.get("http_status"),
                data.get("verified_at"),
                now,
            ),
        )
        self.connection.commit()
        return cur.lastrowid

    def list_source_records(
        self, entity_type: Optional[str] = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM source_records WHERE 1=1"
        params: list[Any] = []
        if entity_type:
            query += " AND entity_type = ?"
            params.append(entity_type)
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        cur = self.connection.cursor()
        cur.execute(query, params)
        return [dict(row) for row in cur.fetchall()]

    def upsert_integration_permission(
        self, capability: str, status: str, required_scope: Optional[str], notes: str
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO integration_permissions
                (capability, status, required_scope, notes, last_checked_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(capability) DO UPDATE SET
                status = excluded.status,
                required_scope = excluded.required_scope,
                notes = excluded.notes,
                last_checked_at = excluded.last_checked_at
            """,
            (capability, status, required_scope, notes, now),
        )
        self.connection.commit()

    def add_notification(self, category: str, title: str, message: str, severity: str = "info") -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO notifications (severity, category, title, message, is_read, created_at)
            VALUES (?, ?, ?, ?, 0, ?)
            """,
            (severity, category, title, message, now),
        )
        self.connection.commit()
        return cur.lastrowid

    def list_notifications(self, unread_only: bool = False, limit: int = 50) -> list[dict[str, Any]]:
        query = "SELECT * FROM notifications"
        if unread_only:
            query += " WHERE is_read = 0"
        query += " ORDER BY id DESC LIMIT ?"
        cur = self.connection.cursor()
        cur.execute(query, (limit,))
        return [dict(row) for row in cur.fetchall()]

    def add_lead(self, data: dict[str, Any]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.connection.cursor()
        cur.execute(
            """
            INSERT INTO leads
                (business_name, decision_maker, role, city, industry, tech_needs,
                 website, public_contact, qualification_score, status, notes,
                 source_url, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["business_name"].strip(),
                data.get("decision_maker"),
                data.get("role"),
                data.get("city"),
                data.get("industry"),
                data.get("tech_needs"),
                data.get("website"),
                data.get("public_contact"),
                int(data.get("qualification_score", 50)),
                data.get("status", "discovered"),
                data.get("notes"),
                data.get("source_url"),
                now,
                now,
            ),
        )
        self.connection.commit()
        return cur.lastrowid

    def list_leads(self, status: Optional[str] = None, limit: int = 50) -> list[dict[str, Any]]:
        query = "SELECT * FROM leads WHERE 1=1"
        params: list[Any] = []
        if status:
            query += " AND LOWER(status) = LOWER(?)"
            params.append(status.strip())
        query += " ORDER BY qualification_score DESC, updated_at DESC LIMIT ?"
        params.append(limit)
        cur = self.connection.cursor()
        cur.execute(query, params)
        return [dict(row) for row in cur.fetchall()]

    def backup_database(self, backup_dir: Optional[str | Path] = None) -> str:
        """Create an atomic SQLite backup using sqlite3's online backup API."""
        import sqlite3 as _sqlite3

        target_dir = Path(backup_dir) if backup_dir else Path(self.db_path).parent / "backups"
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        dest = target_dir / f"linkedin_mcp_{stamp}.db"
        with _sqlite3.connect(str(dest)) as backup_conn:
            self.connection.backup(backup_conn)
        self._audit("database_backup", "system", {"backup_path": str(dest)})
        return str(dest)
