"""LinkedIn platform integrations.

Thin, typed clients over LinkedIn's public REST APIs. Each module is
responsible for one product area and reads access tokens exclusively from
TokenManager — tokens are never exposed to the LLM.
"""

from integrations.linkedin_client import LinkedInClient, LinkedInAPIError
from integrations.profile_api import ProfileAPI
from integrations.posts_api import PostsAPI
from integrations.analytics_api import AnalyticsAPI
from integrations.messaging_api import MessagingAPI
from integrations.invitations_api import InvitationsAPI

__all__ = [
    "LinkedInClient",
    "LinkedInAPIError",
    "ProfileAPI",
    "PostsAPI",
    "AnalyticsAPI",
    "MessagingAPI",
    "InvitationsAPI",
]
