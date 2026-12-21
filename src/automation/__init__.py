"""Automation and workflow execution subpackage.

Manages background scheduling (APScheduler integration), workflow execution,
and action approval gates for sensitive operations.
"""

from automation.scheduler import TaskScheduler
from automation.workflows import WorkflowEngine
from automation.approvals import ApprovalManager

__all__ = ["TaskScheduler", "WorkflowEngine", "ApprovalManager"]
