"""Shared admin alert policy. SMTP authorization stays outside the database."""
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from app import models as m


class MLPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False, frozen=True)
    interval_seconds: int = Field(60, ge=15, le=3600, multiple_of=5)
    window_days: int = Field(14, ge=1, le=90)
    minimum_sample: int = Field(30, ge=10, le=10000)
    ks_floor: float = Field(.20, ge=.01, le=1)
    performance_drop: float = Field(.05, ge=.001, le=1)
    fairness_gap: float = Field(.10, ge=.001, le=1)
    fairness_ratio: float = Field(.80, ge=.01, le=.999)
    email_drift: bool = True
    email_performance: bool = True
    email_fairness: bool = True
    email_deployment: bool = True
    email_recovery: bool = True

    def allows(self, alert, event):
        return (alert.get("source") in ("live", "reviewed")
                and alert.get("type") in ("drift", "performance", "fairness", "deployment")
                and getattr(self, "email_" + alert["type"])
                and (event == "opened" or (event == "resolved" and self.email_recovery)))

    @property
    def any_email(self):
        return any((self.email_drift,self.email_performance,self.email_fairness,self.email_deployment))


def read(db):
    stored = db.scalar(select(m.AdminSettings.ml_preferences).where(m.AdminSettings.id == 1))
    return MLPreferences.model_validate(stored or {})
