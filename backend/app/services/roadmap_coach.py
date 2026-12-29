"""Only catalogue labels and learning preferences may leave the process."""
import json
from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from app.services.ai.provider import build_company_provider
from app.roadmap_catalog_v1 import DATA, ROLES

Text = Annotated[str,StringConstraints(strip_whitespace=True,min_length=5,max_length=520)]


class Coaching(BaseModel):
    model_config = ConfigDict(extra="forbid")
    advice: Text
    project: Text
    relevance: Text
    objective: Text
    exercise: Text


def enrich(settings, topics):
    safe = set(line.split("|")[0] for line in DATA.splitlines())
    focus = next((t for t in topics if t["category"]!="Milestone" and t["gap"]!="Demonstrated"),topics[0])
    n = focus["name"]
    role = settings["role"]
    tips = dict(focus=n,ai=False,
        advice=f"Start with {n}. Use {settings['format'].lower()} in {settings['language']} and finish each session by recording one question.",
        project=f"Build a {role} case study using {n}. Include a baseline, a working deliverable and a written evaluation.",
        relevance=focus["reason"],objective=focus["objective"],
        exercise=f"{focus['objective']}. Try it again with a different input and explain what changed.")
    if not settings["ai"] or n not in safe:
        return tips
    # No names, resume, company names, user-entered text or scores.
    prompt = dict(role=role if role in ROLES else "Custom",topic=n,gap=focus["gap"],
                  level=settings["level"],format=settings["format"],cost=settings["cost"],
                  language=settings["language"] if settings["language"] in
                  ("English","Hindi","Marathi","Spanish","French","German","Tamil","Telugu") else "English")
    try:
        provider = build_company_provider()
        try:
            data = provider.generate_json([{"role":"system","content":
                "Coach a learner in their selected language. Return JSON only, five short strings: "
                "advice, project, relevance (explain the gap and role), objective, exercise. "
                "Focus on the topic. No links, personal claims, scores or schedules."},
                {"role":"user","content":json.dumps(prompt)}],temperature=.2,max_tokens=900)
            tips.update(Coaching.model_validate(data).model_dump(),ai=True)
        finally:
            provider.close()
    except Exception:
        # Never log prompts, upstream bodies or secrets.
        pass
    return tips
