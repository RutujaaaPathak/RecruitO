"""Frozen schema for revision 0043. Offers, joining and the recruiter assistant. Offer versions are never edited."""
import sqlalchemy as sa

from app.schema_parts import col, flag, maybe, number, one_of, person, pk, ref, stamp, when


def define(metadata):
    T = {}

    def table(name, full, *args):
        T[name] = sa.Table(full, metadata, *args)
        return T[name]

    # Offers outlive a deleted listing attempt: the application cannot be removed while an offer refers to it.
    offers = table("offers","job_offers", pk(), ref("application","applications.id","RESTRICT"), ref("company","companies.id"), col("status",server_default="draft"), number("current"), maybe("issued",sa.Integer), when("expires"),
        number("revision"), person("created_by"), stamp(), stamp("updated"), one_of("status","draft pending approved issued accepted declined withdrawn expired"))
    sa.Index("uq_offer_live", offers.c.application, unique=True, postgresql_where=sa.text("status NOT IN ('declined','withdrawn','expired')"))
    sa.Index("ix_offer_company", offers.c.company, offers.c.status)
    table("versions","job_offer_versions", pk(), ref("offer","job_offers.id"), col("number",sa.Integer), col("terms",sa.JSON), col("digest",sa.String(64)), col("reason",server_default=""), person("created_by"), stamp(),
        person("approved_by",True), when("approved"), when("issued"), sa.UniqueConstraint("offer","number"))
    events = table("events","job_offer_events", pk(), ref("offer","job_offers.id"), col("number",sa.Integer), person("actor",True), col("action"), col("note",server_default=""), flag("shared"), maybe("key",sa.String(80)), stamp(),
        sa.UniqueConstraint("offer","key"))
    sa.Index("ix_offer_events", events.c.offer, events.c.id)
    table("joining","joining_records", ref("application","applications.id","RESTRICT",primary_key=True), ref("offer","job_offers.id",None), col("status",server_default="planned"), maybe("day",sa.Date), maybe("proposed",sa.Date),
        col("note",server_default=""), number("revision"), stamp(), stamp("updated"), one_of("status","planned confirmed change_requested joined withdrawn"))
    items = table("items","joining_items", pk(), ref("application","joining_records.application"), col("title",sa.String(160)), col("note",server_default=""), col("side",server_default="candidate"), flag("required","true"),
        col("status",server_default="open"), maybe("reply"), stamp(), stamp("updated"), one_of("side","candidate company"), one_of("status","open done accepted returned"))
    sa.Index("ix_joining_items", items.c.application)
    joined = table("history","joining_events", pk(), ref("application","joining_records.application"), person("actor",True), col("action"), col("details",sa.JSON), stamp())
    sa.Index("ix_joining_events", joined.c.application)
    chats = table("chats","assistant_conversations", pk(), ref("company","companies.id"), person("user_id"), col("title",sa.String(120)), stamp(), stamp("updated"))
    sa.Index("ix_assistant_chats", chats.c.company, chats.c.user_id)
    lines = table("lines","assistant_messages", pk(), ref("chat","assistant_conversations.id"), col("role"), col("body"), col("sources",sa.JSON), maybe("method"), stamp(), one_of("role","user assistant"))
    sa.Index("ix_assistant_lines", lines.c.chat, lines.c.id)
    calls = table("calls","assistant_calls", pk(), ref("chat","assistant_conversations.id"), ref("line","assistant_messages.id",nullable=True), col("tool"), col("arguments",sa.JSON), col("status"), number("ms","0"), maybe("error"), stamp(),
        one_of("status","done failed denied"))
    sa.Index("ix_assistant_calls", calls.c.chat, calls.c.id)
    return T
