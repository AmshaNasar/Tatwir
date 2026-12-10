"""Import every model so Base.metadata is complete (Alembic, tests)."""

from app.models.accounts import RefreshToken, Upload, User
from app.models.business import BusinessProfile, Product, Stall
from app.models.commerce import CodeVisit, CreatorCode, Earning, Order
from app.models.events import Event
from app.models.festival import FestivalEdition, StampTier
from app.models.gigs import (
    Collaboration, ContentPost, Deliverable, Gig, GigApplication, Rating, StorySession,
)
from app.models.safety import AuditLog, Message, MessageThread, NotificationOutbox, Report
from app.models.students import GuardianConsent, PortfolioItem, StudentProfile
from app.models.visitors import Booking, Follow, PassportHolder, Stamp
from app.models.volunteering import Badge, Certificate, VolunteerSignup
from app.models.youth import Ambassador, Endorsement, Internship, InternshipLog, InternshipPlacement

__all__ = [
    "Ambassador", "Endorsement", "Internship", "InternshipLog", "InternshipPlacement",
    "AuditLog", "Badge", "Booking", "BusinessProfile", "Certificate", "CodeVisit", "Collaboration",
    "ContentPost", "CreatorCode", "Deliverable", "Earning", "Event", "FestivalEdition", "Follow", "Gig",
    "GigApplication", "GuardianConsent", "Message", "MessageThread", "NotificationOutbox", "Order",
    "PassportHolder", "PortfolioItem", "Product", "Rating", "RefreshToken", "Report", "Stall", "Stamp",
    "StampTier", "StorySession", "StudentProfile", "Upload", "User", "VolunteerSignup",
]
