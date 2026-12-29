"""Shared by the isolated suites that build old tables from today's models, then migrate."""
from sqlalchemy import text


def before_practice(c):
    """Take video_interviews back to its shape before 0045, so the real migration has its work to do."""
    c.execute(text("alter table video_interviews drop column focus, alter column application_id set not null"))
