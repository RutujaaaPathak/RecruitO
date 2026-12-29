"""Concept-tagged local questions for adaptive practice.

Choice questions come from the reviewed concept catalogue. Numeric ones reuse the
Phase 3 templates. Every level is an editorial label, not a calibrated difficulty:
Beginner contrasts a concept with unrelated skills, Intermediate with its
siblings, Advanced asks for a decision in a situation.
"""
from hashlib import sha256
import random
from app.concept_catalog_v1 import SKILLS, normalize, resolve
from app.services import knowledge_bank as bank


def digest(prompt):
    return sha256(normalize(prompt).encode()).hexdigest()[:32]


def tagged(item, concept, level, kind, family, source):
    return dict(prompt=item["prompt"],options=item.get("options"),key=item["key"],explanation=item["explanation"],
                concept=concept,level=level,kind=kind,family=family,source=source,question=digest(item["prompt"]))


def pool(skill, seed):
    """All local questions for one skill. The same seed always gives the same pool."""
    rows = SKILLS.get(skill,[])
    items = []
    unrelated = [r for name in sorted(SKILLS) if name!=skill for r in SKILLS[name]]
    for row in rows:
        siblings = [r for r in rows if r is not row]
        name,purpose,key = row["name"],row["purpose"],row["key"]
        note = f"Use {name} to {purpose}."
        fix = f"{row['fix']}. This applies {name}, which helps you {purpose}."
        for level,family,prompt,field,others in (
            ("Beginner","purpose",f"What is {name} mainly used for in {skill}?","purpose",unrelated),
            ("Beginner","name",f"Which of these helps you {purpose}?","name",unrelated),
            ("Intermediate","purpose",f"Several {skill} techniques are listed by what they do. Which one describes {name}?","purpose",siblings),
            ("Intermediate","name",f"Within {skill}, which concept fits best when you need to {purpose}?","name",siblings),
            ("Advanced","situation",f"{row['situation']} What is the best next step?","fix",siblings),
            ("Advanced","diagnosis",f"{row['situation']} Which {skill} concept addresses this most directly?","name",siblings)):
            rng = random.Random(f"{seed}:{key}:{level}:{family}")
            wrong = rng.sample([r[field] for r in others if normalize(r[field])!=normalize(row[field])],3)
            options = [row[field],*wrong]
            rng.shuffle(options)
            items.append(tagged(dict(prompt=prompt,options=options,key=options.index(row[field]),
                explanation=fix if field=="fix" or family=="diagnosis" else note),key,level,"choice",f"{key}:{family}","local"))
    for level in bank.LEVELS:
        for variant in range(2):
            # Fresh numbers per session. Repeats of a template are penalized by family.
            for q in bank.fallback(skill,level,seed*2+variant):
                concept = resolve(skill,q["concept"])
                if concept and "key" in q and not q.get("options"):
                    items.append(tagged(q,concept,level,"numeric",f"{concept}:{q['kind'].lower()}","local"))
    return items


def from_ai(skill, level, generated):
    """Keep validated AI items only if their concept label is in the catalogue."""
    items = []
    for q in generated:
        concept = resolve(skill,q["concept"])
        if concept:
            items.append(tagged(q,concept,level,"choice",f"{concept}:ai:{digest(q['prompt'])[:8]}","ai"))
    return items
