"""Internships and Youth Ambassadors.

Adds internships, placements, hour logs, ambassadors and endorsements; a `stipend` earning type
linked to a placement. New tables get the same Supabase lock-down as the rest (RLS on, no access
for the anon/authenticated roles).

Revision ID: d7a1f3b6e824
Revises: c4d8e2f19a37
Create Date: 2026-12-10
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d7a1f3b6e824"
down_revision: str | None = "c4d8e2f19a37"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NEW_TABLES = ("internships", "internship_placements", "internship_logs", "ambassadors", "endorsements")
AREAS = "'liwa','madinat_zayed','ghayathi','ruwais','mirfa','sila','delma','other'"
FUNDING = "'committee','business','other'"


def _base() -> list:
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    ]


def upgrade() -> None:
    op.create_table(
        "internships", *_base(),
        sa.Column("business_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("business_profiles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("title_en", sa.String(200)), sa.Column("title_ar", sa.String(200)),
        sa.Column("description_en", sa.Text()), sa.Column("description_ar", sa.Text()),
        sa.Column("track", sa.String(32), nullable=False),
        sa.Column("area", sa.String(32), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False), sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("hours_per_week", sa.Integer(), nullable=False),
        sa.Column("seats", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("stipend_aed", sa.Numeric(10, 2), nullable=False, server_default="0"),
        sa.Column("min_age", sa.Integer()),
        sa.Column("supervisor_name", sa.String(200), nullable=False),
        sa.Column("funding_requested", sa.String(32), nullable=False, server_default="committee"),
        sa.Column("funding_source", sa.String(32)),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("review_note", sa.Text()),
        sa.CheckConstraint("title_en IS NOT NULL OR title_ar IS NOT NULL", name="title_pair"),
        sa.CheckConstraint("ends_on >= starts_on", name="dates_ordered"),
        sa.CheckConstraint("seats > 0 AND seats <= 50", name="seats_range"),
        sa.CheckConstraint("hours_per_week > 0 AND hours_per_week <= 40", name="hours_range"),
        sa.CheckConstraint("stipend_aed >= 0", name="stipend_nonneg"),
        sa.CheckConstraint("min_age IS NULL OR (min_age >= 13 AND min_age <= 30)", name="min_age_range"),
        sa.CheckConstraint("track IN ('documenting','marketing','guiding','hosting','operations')",
                           name="track"),
        sa.CheckConstraint(f"area IN ({AREAS})", name="area"),
        sa.CheckConstraint(f"funding_requested IN ({FUNDING})", name="funding_requested"),
        sa.CheckConstraint(f"funding_source IN ({FUNDING})", name="funding_source"),
        sa.CheckConstraint("status IN ('draft','pending','open','closed','rejected')", name="status"),
    )
    op.create_table(
        "internship_placements", *_base(),
        sa.Column("internship_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("internships.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("student_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("student_profiles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("message", sa.Text()),
        sa.Column("status", sa.String(32), nullable=False, server_default="applied"),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("completion_note", sa.Text()),
        sa.Column("verified_hours", sa.Numeric(6, 1)),
        sa.Column("verification_code", sa.String(16), unique=True),
        sa.UniqueConstraint("internship_id", "student_id", name=op.f("uq_internship_placements_internship_id_student_id")),
        sa.CheckConstraint("status IN ('applied','active','rejected','withdrawn','completed')",
                           name="status"),
    )
    op.create_table(
        "internship_logs", *_base(),
        sa.Column("placement_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("internship_placements.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("work_date", sa.Date(), nullable=False),
        sa.Column("hours", sa.Numeric(4, 1), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="submitted"),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("hours > 0 AND hours <= 12", name="hours_range"),
        sa.CheckConstraint("status IN ('submitted','verified','rejected')", name="status"),
    )
    op.create_table(
        "ambassadors", *_base(),
        sa.Column("student_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("student_profiles.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("area", sa.String(32), nullable=False),
        sa.Column("citation_en", sa.Text()), sa.Column("citation_ar", sa.Text()),
        sa.Column("appointed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("appointed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(f"area IN ({AREAS})", name="area"),
    )
    op.create_table(
        "endorsements", *_base(),
        sa.Column("ambassador_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("ambassadors.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("student_profiles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("note", sa.String(500), nullable=False),
        sa.UniqueConstraint("ambassador_id", "student_id", name=op.f("uq_endorsements_ambassador_id_student_id")),
    )

    op.add_column("earnings", sa.Column("placement_id", postgresql.UUID(as_uuid=True),
                                        sa.ForeignKey("internship_placements.id", ondelete="SET NULL")))
    op.create_index("ix_earnings_placement_id", "earnings", ["placement_id"])
    op.create_index("uq_earnings_stipend_placement", "earnings", ["placement_id"], unique=True,
                    postgresql_where=sa.text("type = 'stipend'"))
    op.drop_constraint("type", "earnings", type_="check")
    op.create_check_constraint("type", "earnings", "type IN ('gig_fee','commission','stipend')")

    for t in NEW_TABLES:
        op.execute(f"ALTER TABLE public.{t} ENABLE ROW LEVEL SECURITY")
    op.execute("""
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    EXECUTE 'REVOKE ALL ON public.internships, public.internship_placements, public.internship_logs, '
            'public.ambassadors, public.endorsements FROM anon';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    EXECUTE 'REVOKE ALL ON public.internships, public.internship_placements, public.internship_logs, '
            'public.ambassadors, public.endorsements FROM authenticated';
  END IF;
END $$;
""")


def downgrade() -> None:
    op.execute("DELETE FROM earnings WHERE type = 'stipend'")
    op.drop_constraint("type", "earnings", type_="check")
    op.create_check_constraint("type", "earnings", "type IN ('gig_fee','commission')")
    op.drop_index("uq_earnings_stipend_placement", table_name="earnings")
    op.drop_index("ix_earnings_placement_id", table_name="earnings")
    op.drop_column("earnings", "placement_id")
    for t in reversed(NEW_TABLES):
        op.drop_table(t)
