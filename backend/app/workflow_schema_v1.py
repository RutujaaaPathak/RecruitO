"""Frozen schema for revision 0042. Hiring workflows, interview details, scheduling plans and scorecards.

Published workflow versions and rubrics never change. An application keeps the version it started with.
"""
import sqlalchemy as sa

from app.schema_parts import col, flag, maybe, number, one_of, person, pk, ref, stamp, when

KINDS = "review screening mcq aptitude coding practical technical_interview hr_interview manager_interview documents decision offer joining custom"
STATES = "active on_hold selected rejected withdrawn completed"
ACTIONS = "start advance return hold resume skip select reject withdraw reopen complete override"


def define(metadata):
    T = {}

    def table(name, full, *args):
        T[name] = sa.Table(full, metadata, *args)
        return T[name]

    rubrics = table("rubrics","scorecard_rubrics", pk(), ref("company","companies.id"), col("name",sa.String(100)), number("number"), flag("archived"), person("created_by"), stamp(),
        sa.UniqueConstraint("company","name","number"))
    criteria = table("criteria","scorecard_criteria", pk(), ref("rubric","scorecard_rubrics.id"), col("position",sa.Integer), col("name",sa.String(100)), col("guidance",server_default=""), col("weight",sa.Integer),
        sa.UniqueConstraint("rubric","position"), sa.CheckConstraint("weight BETWEEN 1 AND 100"))
    templates = table("templates","workflow_templates", pk(), ref("company","companies.id"), col("name",sa.String(100)), col("note",server_default=""), flag("archived"), person("created_by"), stamp(), stamp("updated"),
        sa.UniqueConstraint("company","name"))
    versions = table("versions","workflow_versions", pk(), ref("template","workflow_templates.id"), number("number"), col("status",server_default="draft"), person("created_by"), stamp(), when("published"),
        sa.UniqueConstraint("template","number"), one_of("status","draft published"))
    sa.Index("uq_workflow_draft", versions.c.template, unique=True, postgresql_where=sa.text("status = 'draft'"))
    stages = table("stages","workflow_stages", pk(), ref("version","workflow_versions.id"), col("position",sa.Integer), col("name",sa.String(80)), col("kind"), flag("optional"), maybe("days",sa.Integer),
        ref("assessment","assessments.id","SET NULL",True), ref("rubric","scorecard_rubrics.id",None,True), col("requires",sa.JSON), col("instructions",server_default=""),
        sa.UniqueConstraint("version","position"), one_of("kind",KINDS), sa.CheckConstraint("days BETWEEN 1 AND 365"))
    table("reviewers","workflow_stage_reviewers", ref("stage","workflow_stages.id",primary_key=True), person("user_id",primary_key=True))
    table("jobs","workflow_jobs", ref("job","jobs.id",primary_key=True), ref("version","workflow_versions.id",None), person("assigned_by"), stamp("updated"))
    instances = table("instances","workflow_instances", pk(), ref("application","applications.id",unique=True), ref("version","workflow_versions.id",None), ref("stage","workflow_stages.id",None),
        col("state",server_default="active"), stamp("entered"), when("due"), number("revision"), stamp(), one_of("state",STATES))
    sa.Index("ix_workflow_board", instances.c.version, instances.c.stage, instances.c.state)
    moves = table("moves","workflow_transitions", pk(), ref("instance","workflow_instances.id"), col("action"), ref("from_stage","workflow_stages.id",None,True), ref("to_stage","workflow_stages.id",None,True),
        maybe("from_state"), col("to_state"), person("actor",True), col("reason",server_default=""), maybe("key",sa.String(80)), maybe("digest",sa.String(64)), stamp(),
        one_of("action",ACTIONS), sa.UniqueConstraint("instance","key"))
    sa.Index("ix_workflow_moves", moves.c.instance, moves.c.id)
    reviews = table("reviews","workflow_reviews", pk(), ref("instance","workflow_instances.id"), ref("stage","workflow_stages.id",None), person("reviewer"), col("status",server_default="assigned"),
        col("note",server_default=""), when("due"), stamp(), when("finished"), sa.UniqueConstraint("instance","stage","reviewer"), one_of("status","assigned done"))
    sa.Index("ix_workflow_reviewer", reviews.c.reviewer, reviews.c.status)
    tests = table("tests","workflow_assessments", pk(), ref("instance","workflow_instances.id"), ref("stage","workflow_stages.id",None), ref("assignment","assessment_assignments.id","SET NULL",True,unique=True), number("attempt"),
        col("status",server_default="assigned"), when("opens"), when("closes"), maybe("percentage",sa.Integer), col("note",server_default=""), person("reviewed_by",True), stamp(), when("finished"),
        sa.UniqueConstraint("instance","stage","attempt"), one_of("status","assigned submitted passed not_passed missed"))
    sa.Index("ix_workflow_tests_due", tests.c.closes, postgresql_where=sa.text("status = 'assigned'"))
    notes = table("notes","application_notes", pk(), ref("application","applications.id"), person("author"), col("body"), flag("shared"), stamp())
    sa.Index("ix_application_notes", notes.c.application)
    table("rooms","interview_rooms", pk(), ref("company","companies.id"), col("name",sa.String(80)), flag("archived"), sa.UniqueConstraint("company","name"))
    details = table("details","interview_details", ref("interview","interviews.id",primary_key=True), col("kind",server_default="technical_interview"), col("mode",server_default="online"), maybe("link"), maybe("venue"),
        ref("room","interview_rooms.id","SET NULL",True), col("instructions",server_default=""), maybe("timezone"), ref("rubric","scorecard_rubrics.id",None,True), ref("stage","workflow_stages.id",None,True),
        maybe("cancel_reason"), maybe("attendance"), stamp("updated"), one_of("mode","online onsite phone"), one_of("attendance","attended candidate_absent interviewer_absent"))
    sa.Index("ix_interview_room", details.c.room)
    table("panel","interview_panel", ref("interview","interviews.id",primary_key=True), person("user_id",primary_key=True))
    sa.Index("ix_interview_panel_user", T["panel"].c.user_id)
    table("plans","interview_plans", pk(), ref("company","companies.id"), person("created_by"), col("spec",sa.JSON), col("result",sa.JSON), col("status",server_default="draft"), stamp(), when("decided"),
        one_of("status","draft applied discarded"))
    cards = table("cards","scorecards", pk(), ref("application","applications.id"), ref("interview","interviews.id",nullable=True), ref("stage","workflow_stages.id",None,True), ref("rubric","scorecard_rubrics.id",None), person("reviewer"),
        col("status",server_default="draft"), maybe("recommendation"), maybe("confidence"), col("strengths",server_default=""), col("clarify",server_default=""), col("improve",server_default=""), number("revision"), stamp(), when("due"), when("submitted"),
        one_of("status","draft submitted"), one_of("recommendation","strong_yes yes unsure no strong_no"), one_of("confidence","low medium high"),
        sa.CheckConstraint("status = 'draft' OR (recommendation IS NOT NULL AND confidence IS NOT NULL AND submitted IS NOT NULL)",name="ck_scorecard_complete"))
    sa.Index("uq_scorecard_interview", cards.c.interview, cards.c.reviewer, unique=True, postgresql_where=sa.text("interview IS NOT NULL"))
    sa.Index("uq_scorecard_stage", cards.c.application, cards.c.stage, cards.c.reviewer, unique=True, postgresql_where=sa.text("interview IS NULL"))
    sa.Index("ix_scorecard_reviewer", cards.c.reviewer, cards.c.status)
    table("scores","scorecard_scores", ref("card","scorecards.id",primary_key=True), ref("criterion","scorecard_criteria.id",None,primary_key=True), col("score",sa.Integer), col("evidence",server_default=""),
        sa.CheckConstraint("score BETWEEN 1 AND 5"))
    return T
