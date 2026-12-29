"""Frozen schema for revision 0040. Hiring teams, their audit trail and the event outbox.

The account that created a company stays its owner through companies.user_id, so it has no membership row.
"""
import sqlalchemy as sa

from app.schema_parts import col, maybe, number, one_of, person, pk, ref, stamp, when

ROLES = "hiring_manager recruiter technical_interviewer hr_interviewer viewer"


def define(metadata):
    members = sa.Table("hiring_members", metadata, pk(), ref("company","companies.id"), person("user_id"), col("role"), col("status",server_default="active"),
        ref("calendar","interview_calendars.id","SET NULL",True), person("added_by",True), stamp(), when("ended"),
        one_of("role",ROLES), one_of("status","active revoked"))
    # An account works for one company at a time, so every tenant check has one answer.
    sa.Index("uq_hiring_member_active", members.c.user_id, unique=True, postgresql_where=sa.text("status = 'active'"))
    sa.Index("ix_hiring_member_company", members.c.company, members.c.status)
    invites = sa.Table("hiring_invites", metadata, pk(), ref("company","companies.id"), col("email",sa.String(255)), col("role"), col("token",sa.String(64),unique=True),
        col("status",server_default="pending"), when("expires"), person("created_by"), person("accepted_by",True), stamp(), when("decided"),
        one_of("role",ROLES), one_of("status","pending accepted revoked"))
    sa.Index("uq_hiring_invite_pending", invites.c.company, invites.c.email, unique=True, postgresql_where=sa.text("status = 'pending'"))
    audit = sa.Table("hiring_audit", metadata, pk(), ref("company","companies.id"), person("actor",True), col("action"), col("kind"), maybe("target",sa.Integer),
        col("details",sa.JSON), maybe("correlation",sa.String(64)), stamp())
    sa.Index("ix_hiring_audit", audit.c.company, audit.c.id)
    sa.Index("ix_hiring_audit_target", audit.c.company, audit.c.kind, audit.c.target)
    # Written in the same transaction as the change it announces. The unique key makes a repeat harmless.
    events = sa.Table("hiring_events", metadata, pk(), col("key",sa.String(160),unique=True), col("kind"), ref("company","companies.id",nullable=True), col("payload",sa.JSON),
        maybe("correlation",sa.String(64)), col("status",server_default="pending"), number("attempts","0"), stamp("due"), when("lease"), maybe("error"), stamp(), when("finished"),
        one_of("status","pending done failed"))
    sa.Index("ix_hiring_events_due", events.c.due, postgresql_where=sa.text("status = 'pending'"))
    return dict(members=members,invites=invites,audit=audit,events=events)
