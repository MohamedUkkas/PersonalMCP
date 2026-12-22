"""Work done in the background by both the MCP server and ``runner.py``.

Running in two processes at once is safe: every routine and post is claimed in
the database first, so it runs only once.
"""

from __future__ import annotations

from automation.scheduler import TaskScheduler
from logger import logger
from services.discovery_service import DiscoveryService
from services.email_outreach_service import EmailOutreachService
from services.monitoring_service import MonitoringService
from services.publishing_service import PublishingService


class BackgroundService:
    def __init__(self, db, publishing=None, scheduler=None, discovery=None, monitoring=None, emails=None) -> None:
        self.db = db
        self.publishing = publishing or PublishingService(db=db)
        self.emails = emails or EmailOutreachService(db, approvals=self.publishing.approvals)
        self.scheduler = scheduler or TaskScheduler(db=db)
        self.discovery = discovery or DiscoveryService(db=db)
        self.monitoring = monitoring or MonitoringService(db=db)

    def tick(self) -> None:
        """Do everything that is due. Never raises, so the loop keeps running."""
        try:
            for result in self.publishing.run_due_posts():
                logger.info("Scheduled post %s: %s", result["action_id"], result["status"])
        except Exception:
            logger.exception("Checking scheduled posts failed")
        try:
            for result in self.emails.run_due():
                logger.info("Email %s: %s", result["action_id"], result["status"])
        except Exception:
            logger.exception("Sending emails failed")
        try:
            self.emails.mailbox.check_if_due()
        except Exception:
            logger.exception("Checking the mailbox failed")
        try:
            done = self.scheduler.run_due_routines(self.discovery, self.monitoring)
            for item in done["executed"]:
                logger.info("Routine %s: %s", item["task_name"], item["status"])
        except Exception:
            logger.exception("Checking routines failed")
