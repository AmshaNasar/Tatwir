"""All enum value sets in one place (brief §5). Stored as VARCHAR + CHECK constraint."""

from sqlalchemy import Enum as SAEnum

ROLES = ("organiser", "business", "student")
USER_STATUSES = ("pending", "active", "suspended", "rejected")
LANGS = ("en", "ar")

BUSINESS_CATEGORIES = (
    "farm", "date_grower", "food", "crafts", "family_business", "tour_guide", "experience", "other",
)
AREAS = ("liwa", "madinat_zayed", "ghayathi", "ruwais", "mirfa", "sila", "delma", "other")

EVENT_TYPES = ("tour", "heritage_site", "farm_visit", "harvest", "workshop", "seasonal_event", "other")
INTERESTS = ("heritage", "desert_nature", "farms_food", "crafts", "adventure", "family")
EVENT_STATUSES = ("draft", "pending", "published", "cancelled", "completed")

EDUCATION_LEVELS = ("school", "university")
SKILLS = ("video", "photography", "copywriting_ar", "copywriting_en", "design", "editing", "voiceover")
PLATFORMS = ("instagram", "tiktok", "snapchat", "youtube", "x")
CONSENT_STATUSES = ("pending", "approved", "declined", "revoked")

GIG_STATUSES = ("draft", "open", "filled", "completed", "cancelled")
APPLICATION_INITIATORS = ("student", "business")
APPLICATION_STATUSES = ("pending", "accepted", "rejected", "withdrawn", "declined")
COLLAB_STATUSES = ("story_session", "creating", "submitted", "changes_requested", "approved", "cancelled")
SESSION_STATUSES = ("scheduled", "completed", "cancelled")
HERITAGE_TOPICS = (
    "farming", "dates", "water", "crafts", "family_history", "camels", "falconry", "food", "other",
)
DELIVERABLE_STATUSES = ("submitted", "approved", "changes_requested")

ORDER_CHANNELS = ("whatsapp", "pickup", "in_person")
ORDER_STATUSES = ("pending", "confirmed", "fulfilled", "cancelled")
EARNING_TYPES = ("gig_fee", "commission", "stipend")
EARNING_STATUSES = ("owed", "paid", "void")
FUNDING_SOURCES = ("committee", "business", "other")

SIGNUP_STATUSES = ("applied", "approved", "rejected", "attended", "no_show")
BADGE_KINDS = (
    "storyteller_1", "storyteller_5", "volunteer_10h", "volunteer_25h",
    *(f"heritage_{t}" for t in HERITAGE_TOPICS),
)

# Internships: placements with local businesses, often funded by the committee (government).
INTERNSHIP_TRACKS = ("documenting", "marketing", "guiding", "hosting", "operations")
INTERNSHIP_STATUSES = ("draft", "pending", "open", "closed", "rejected")
PLACEMENT_STATUSES = ("applied", "active", "rejected", "withdrawn", "completed")
LOG_STATUSES = ("submitted", "verified", "rejected")

STAMP_SOURCES = ("stall", "event")
FOLLOW_SOURCES = ("stamp", "manual")
BOOKING_STATUSES = ("booked", "checked_in", "cancelled", "no_show")

REPORT_TARGETS = ("user", "message", "gig", "event", "content_post")
REPORT_STATUSES = ("open", "reviewing", "resolved", "dismissed")
NOTIFY_CHANNELS = ("email", "sms", "in_app")
OUTBOX_STATUSES = ("pending", "sent", "failed")
UPLOAD_KINDS = ("image", "private_doc")


def str_enum(values: tuple[str, ...], name: str) -> SAEnum:
    return SAEnum(
        *values,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        length=32,
    )


def array_subset_check(column: str, values: tuple[str, ...]) -> str:
    """SQL for: every element of a text[] column is one of `values`."""
    quoted = ",".join(f"'{v}'" for v in values)
    return f"{column} <@ ARRAY[{quoted}]::text[]"
