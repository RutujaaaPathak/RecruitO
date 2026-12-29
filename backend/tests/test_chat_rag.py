"""Tests for the Phase-2 RAG chatbot: LLM text call, grounding prompt, RBAC,
persistence, fallback, and no-hallucination guarantees (hermetic, no DB / API).
"""
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.auth import RoleChecker  # noqa: E402
from app.models import (  # noqa: E402
    Application,
    ApplicationStatusEnum,
    ChatMessage,
    ChatSession,
    RoleEnum,
    User,
)
from app.routes.chat import _owned_application, _owned_session  # noqa: E402
from app.services import llm_client  # noqa: E402
from app.services.rag_chat import (  # noqa: E402
    ChatContext,
    FALLBACK_NOTICE,
    SYSTEM_PROMPT,
    build_context_section,
    build_grounding_prompt,
    generate_chat_reply,
    run_chat_turn,
    title_from_message,
)
from app.services.resume_retriever import RetrievedChunk  # noqa: E402

RESUME = (
    "Sara Chen. Python developer with Django, PostgreSQL and Docker experience. "
    "Built REST APIs on AWS and deployed microservices."
)
JOB_TITLE = "Backend Engineer"
JOB_COMPANY = "Acme Inc"
JOB_SKILLS = ["python", "django", "aws", "kubernetes"]
JOB_DESC = "Backend engineer. Requires Python, Django, AWS and Kubernetes experience."
CHUNKS = [
    RetrievedChunk(chunk_id=1, chunk_index=0, section="experience", score=88,
                   content="Built Django REST APIs on AWS with PostgreSQL."),
    RetrievedChunk(chunk_id=2, chunk_index=1, section="skills", score=40,
                   content="Docker and CI/CD tooling."),
]


def _ctx(**overrides):
    base = dict(
        user_name="Sara Chen",
        user_email="sara@example.com",
        profile_skills=["python", "django"],
        resume_text=RESUME,
        job_title=JOB_TITLE,
        job_company=JOB_COMPANY,
        job_skills=list(JOB_SKILLS),
        job_description=JOB_DESC,
        ats_score=62,
        semantic_score=71,
        retrieved_chunks=list(CHUNKS),
        model_used="all-MiniLM-L6-v2",
        used_fallback=False,
    )
    base.update(overrides)
    return ChatContext(**base)


def _conversation(*turns):
    return [{"role": r, "content": c} for r, c in turns]


# ---------------------------------------------------------------------------
# generate_text() on the LLM client (generate_json stays JSON-only)
# ---------------------------------------------------------------------------

def test_generate_text_no_key_raises_not_configured(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with pytest.raises(llm_client.LLMNotConfigured):
        llm_client.generate_text("hi")


def test_generate_text_http_error_raises_llm_error(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "test-key")

    class FakeResp:
        status_code = 429
        text = "rate limited"

        def raise_for_status(self):
            from httpx import HTTPStatusError, Request

            raise HTTPStatusError(
                "429 Too Many Requests",
                request=Request("POST", "http://x"),
                response=self,
            )

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            return FakeResp()

    monkeypatch.setattr(llm_client.httpx, "Client", lambda **kw: FakeClient())
    with pytest.raises(llm_client.LLMError):
        llm_client.generate_text("hi")


def test_generate_text_returns_raw_text(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "test-key")

    class FakeResp:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [{"message": {"content": "Hello! This is a plain answer."}}]
            }

        @property
        def text(self):
            return ""

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            return FakeResp()

    monkeypatch.setattr(llm_client.httpx, "Client", lambda **kw: FakeClient())
    assert llm_client.generate_text("hi") == "Hello! This is a plain answer."


# ---------------------------------------------------------------------------
# Grounding: system prompt + context + prompt builder
# ---------------------------------------------------------------------------

def test_system_prompt_forbids_hallucination_and_stays_in_domain():
    lower = SYSTEM_PROMPT.lower()
    assert "never invent" in lower
    assert "only in the supplied context" in lower
    assert "not present in the supplied resume" in lower
    assert "say so plainly" in lower
    assert "stay within resume, jobs, applications, interviews, skills and career topics" in lower


def test_build_context_section_includes_resume_and_job():
    section = build_context_section(_ctx())
    assert "Sara Chen" in section
    assert "sara@example.com" in section
    assert "LATEST RESUME TEXT" in section and "PostgreSQL" in section
    assert JOB_TITLE in section and "Acme Inc" in section
    assert "ats match score: 62" in section.lower()
    assert "71" in section
    assert "Built Django REST APIs on AWS" in section  # retrieved chunk grounded


def test_build_context_section_handles_no_resume_and_no_job():
    ctx = _ctx(resume_text=None, job_title=None, job_company=None,
               job_skills=[], job_description=None, retrieved_chunks=[],
               ats_score=None, semantic_score=None)
    section = build_context_section(ctx)
    assert "(none uploaded)" in section
    assert "(none — the candidate did not select a job)" in section


def test_build_grounding_prompt_includes_history_and_question():
    conversation = _conversation(
        ("user", "Do I match this job?"),
        ("assistant", "You match Python/Django."),
        ("user", "Should I apply for Kubernetes roles?"),
    )
    prompt = build_grounding_prompt(_ctx(), conversation)
    assert "Do I match this job?" in prompt
    assert "You match Python/Django." in prompt
    assert "Should I apply for Kubernetes roles?" in prompt
    assert "SUPPLIED CONTEXT" in prompt


def test_build_grounding_prompt_caps_history_length():
    turns = [{"role": "user", "content": f"turn{i}"} for i in range(30)]
    prompt = build_grounding_prompt(_ctx(), turns)
    # Only the most recent turns are included.
    assert "turn0" not in prompt
    assert "turn29" in prompt


# ---------------------------------------------------------------------------
# Sources returned with the assistant reply
# ---------------------------------------------------------------------------

def test_generate_chat_reply_llm_path_returns_sources():
    def fake_llm(prompt, system=None):
        # System prompt is the strict grounding prompt; user content is grounded.
        assert system == SYSTEM_PROMPT
        assert "Sara Chen" in prompt and "PostgreSQL" in prompt
        return "Focus on Kubernetes next."

    result = generate_chat_reply(_ctx(), _conversation(("user", "Hi")), llm_call=fake_llm)
    assert result["generated_by"] == "llm"
    assert result["reply"] == "Focus on Kubernetes next."
    assert result["notice"] is None
    assert result["model_used"] == "all-MiniLM-L6-v2"
    assert len(result["sources"]) == 2
    assert result["sources"][0]["chunk_id"] == 1
    assert result["sources"][0]["section"] == "experience"


def test_sources_content_capped():
    import app.services.rag_chat as rag_chat
    long_chunk = RetrievedChunk(chunk_id=9, chunk_index=0, section="general",
                                score=10, content="x" * 5000)
    sources = rag_chat._to_sources([long_chunk])
    assert len(sources[0]["content"]) <= 2000


# ---------------------------------------------------------------------------
# Fallback on LLM failure (keeps grounding)
# ---------------------------------------------------------------------------

def test_fallback_on_llm_error_is_grounded():
    def broken_llm(prompt, system=None):
        raise RuntimeError("connection refused")

    result = generate_chat_reply(_ctx(), _conversation(("user", "Am I a fit?")), llm_call=broken_llm)
    assert result["generated_by"] == "fallback"
    assert "connection refused" in result["notice"]
    assert FALLBACK_NOTICE in result["notice"]
    assert len(result["sources"]) == 2
    # Fallback only mentions facts from the context: no invented skills.
    reply_lower = result["reply"].lower()
    assert "kubernetes" in reply_lower  # required but missing, from context
    assert "python" in reply_lower      # matched, from the resume
    for invented in ("machine learning", "rust", "blockchain"):
        assert invented not in reply_lower


def test_missing_gemini_configuration(monkeypatch):
    import pytest
    from app.services.rag_chat import ChatUnavailable
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ChatUnavailable, match="not configured"):
        generate_chat_reply(_ctx(), _conversation(("user", "How do I improve my resume?")))


def test_fallback_with_no_resume_does_not_invent_experience():
    ctx = _ctx(resume_text=None, job_title=None, job_description=None,
               job_skills=[], retrieved_chunks=[], ats_score=None, semantic_score=None)
    result = generate_chat_reply(ctx, _conversation(("user", "Am I experienced?")),
                                 llm_call=lambda p, system=None: (_ for _ in ()).throw(RuntimeError("down")))
    assert result["generated_by"] == "fallback"
    assert "no resume uploaded" in result["reply"]
    assert "AWS" not in result["reply"]


# ---------------------------------------------------------------------------
# Persistence of every user and assistant message
# ---------------------------------------------------------------------------

class FakeDB:
    def __init__(self):
        self.added = []

    def add(self, row):
        self.added.append(row)

    def flush(self):
        return None

    def commit(self):
        return None


def test_run_chat_turn_persists_user_and_assistant_messages():
    db = FakeDB()
    session = ChatSession(id=55, user_id=1)

    assistant_row, user_row, meta = run_chat_turn(
        db, session, "Am I a good fit?", _ctx(),
        llm_call=lambda prompt, system=None: "Yes, especially Django."
    )

    assert len(db.added) == 2
    assert isinstance(user_row, ChatMessage) and user_row.role == "user"
    assert user_row.content == "Am I a good fit?"
    assert isinstance(assistant_row, ChatMessage) and assistant_row.role == "assistant"
    assert assistant_row.content == "Yes, especially Django."
    assert assistant_row.generated_by == "llm"
    assert assistant_row.model_used == "all-MiniLM-L6-v2"
    assert assistant_row.sources == meta["sources"]


def test_run_chat_turn_persists_assistant_fallback_metadata():
    db = FakeDB()
    session = ChatSession(id=1, user_id=1)
    assistant_row, _user_row, result = run_chat_turn(
        db, session, "Hi", _ctx(),
        llm_call=lambda prompt, system=None: (_ for _ in ()).throw(RuntimeError("boom"))
    )
    assert result["generated_by"] == "fallback"
    assert assistant_row.generated_by == "fallback"
    assert "boom" in assistant_row.content or "LLM" in result["notice"] or "boom" in result["notice"]
    assert isinstance(assistant_row.sources, list)


def test_run_chat_turn_history_reaches_prompt():
    db = FakeDB()
    session = ChatSession(id=1, user_id=1)
    history = _conversation(
        ("user", "What should I learn?"),
        ("assistant", "Try Kubernetes."),
    )

    captured = {}

    def fake_llm(prompt, system=None):
        captured["prompt"] = prompt
        return "ok"

    session.messages = [
        ChatMessage(id=1, session_id=1, role=t["role"], content=t["content"])
        for t in history
    ]
    run_chat_turn(db, session, "Tell me more", _ctx(), llm_call=fake_llm)
    assert "What should I learn?" in captured["prompt"]
    assert "Try Kubernetes." in captured["prompt"]


def test_title_from_message_truncates():
    assert title_from_message("  Am I a good fit?  ") == "Am I a good fit?"
    t = title_from_message("x" * 200)
    assert len(t) <= 60 and t.endswith("...")


# ---------------------------------------------------------------------------
# RBAC / ownership + authentication role gate
# ---------------------------------------------------------------------------

class FakeQuery:
    def __init__(self, result):
        self._result = result

    def filter(self, *a, **k):
        return self

    def first(self):
        return self._result[0] if self._result else None


class FakeSession:
    def __init__(self, result):
        self._result = result

    def query(self, model):
        return FakeQuery(self._result)


def _user(role, id_=1):
    return User(id=id_, name="x", email=f"{id_}@x.com", password="p", role=role)


def _application(user_id=1, id_=10):
    app = Application(id=id_, job_id=5, user_id=user_id,
                      status=ApplicationStatusEnum.applied)
    return app


from fastapi import HTTPException


def test_role_checker_blocks_non_candidates():
    assert RoleChecker(["user"])(current_user=_user(RoleEnum.user)) is not None
    with pytest.raises(HTTPException) as exc:
        RoleChecker(["user"])(current_user=_user(RoleEnum.company))
    assert exc.value.status_code == 403


def test_owned_application_missing_returns_404():
    with pytest.raises(HTTPException) as exc:
        _owned_application(FakeSession([]), _user("user"), 10)
    assert exc.value.status_code == 404


def test_owned_application_other_users_returns_403():
    with pytest.raises(HTTPException) as exc:
        _owned_application(FakeSession([_application(user_id=2)]), _user("user", id_=1), 10)
    assert exc.value.status_code == 403


def test_owned_application_owner_allowed():
    app = _owned_application(FakeSession([_application(user_id=1)]), _user("user", id_=1), 10)
    assert app.user_id == 1


def test_owned_session_missing_returns_404():
    with pytest.raises(HTTPException) as exc:
        _owned_session(FakeSession([]), _user("user"), 3)
    assert exc.value.status_code == 404


def test_owned_session_other_users_returns_403():
    other = ChatSession(id=3, user_id=2)
    with pytest.raises(HTTPException) as exc:
        _owned_session(FakeSession([other]), _user("user", id_=1), 3)
    assert exc.value.status_code == 403


def test_owned_session_owner_allowed():
    mine = ChatSession(id=3, user_id=1)
    session = _owned_session(FakeSession([mine]), _user("user", id_=1), 3)
    assert session.id == 3

# --- Small talk, questions outside careers and the HR round -----------------

def _person(**k):
    return ChatContext(user_name="Test", user_email="test@example.com", **k)


def _ask(monkeypatch, *turns, ctx=None):
    from app.services import rag_chat
    asked = []
    monkeypatch.setattr(rag_chat, "_gemini_reply", lambda intent, subjects, *style: (asked.append((intent, subjects)) or "ADVICE", "model"))
    talk = [{"role": "user" if i % 2 == 0 else "assistant", "content": t} for i, t in enumerate(turns)]
    return generate_chat_reply(ctx or _person(), talk)["reply"], asked


@pytest.mark.parametrize("text,start", [
    ("hi", "Hello!"), ("Hello there!", "Hello!"), ("Thanks!", "You're welcome"), ("ok thank you so much", "You're welcome"),
    ("What is the weather today?", "That is outside"), ("Tell me a joke about cricket", "That is outside"),
])
def test_small_talk_gets_no_career_lecture(monkeypatch, text, start):
    reply, asked = _ask(monkeypatch, text)
    assert reply.startswith(start) and not asked


@pytest.mark.parametrize("text", [
    "How do I improve my resume?", "I am a fresher, how do I start my career?", "How do I learn Docker?",
    "What salary should I ask for?", "Should I join a startup or a big company?",
])
def test_career_questions_are_answered(monkeypatch, text):
    reply, asked = _ask(monkeypatch, text)
    assert asked and "ADVICE" in reply


def test_short_follow_up_keeps_the_topic(monkeypatch):
    _, asked = _ask(monkeypatch, "How do I prepare for an interview?", "ADVICE", "Give me an example")
    assert asked[0][0] == "interview"


def test_rejection_question_states_the_record_first(monkeypatch):
    reply, _ = _ask(monkeypatch, "why was i rejected", ctx=_person(applications=["Developer at Example: applied"]))
    assert reply.startswith("None of your applications is marked as rejected.")
    reply, _ = _ask(monkeypatch, "why was i rejected", ctx=_person(applications=["Developer at Example: rejected"]))
    assert reply.startswith("Marked as rejected:") and "does not know the company's reason" in reply


def test_hr_interview_is_the_round_not_a_job_in_hr(monkeypatch):
    from app.services import rag_chat
    sent = []

    class Provider:
        def generate_text(self, messages, **kw):
            sent.append(messages[-1]["content"])
            return "ADVICE"

        def close(self):
            pass
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test")
    monkeypatch.setattr(rag_chat, "build_ai_provider", lambda settings: Provider())
    generate_chat_reply(_person(), [{"role": "user", "content": "How do I prepare for an HR interview?"}])
    assert "not applying for a job in HR" in sent[0] and "Focus: HR" not in sent[0]


# --- Questions about the account, advice topics and a silent service --------

@pytest.mark.parametrize("text,kind", [
    ("When is my next interview?", "interviews"), ("mera interview kab hai?", "interviews"), ("Do I have any offer?", "offers"),
    ("What is my joining date?", "joining"), ("What is left before I join?", "joining"), ("What is the status of my applications?", "applications"),
    ("Which application has the best match?", "match"), ("Which jobs suit me best?", "jobs"), ("Do I have any pending test?", "tests"),
    ("What did I score in my last assessment?", "results"), ("Any invitations?", "invitations"), ("Is my profile complete?", "profile"),
    ("What should I do today?", "today"), ("How do I change my password?", "how"), ("Can I reschedule my interview?", "how"),
])
def test_account_questions_are_recognised(text, kind):
    from app.services import chat_account
    assert chat_account.intent(text) == kind


@pytest.mark.parametrize("text", [
    "How do I prepare for an interview?", "How do I negotiate my offer?", "Give me 3 SQL interview questions", "How can I improve my resume?",
    "Which mandatory requirements are missing?", "What should I study today?", "What is the weather today?", "Why was I rejected?",
    "Which resume version should I use for this job?", "How do I follow up on an application?",
])
def test_other_questions_are_not_taken_for_account_questions(text):
    from app.services import chat_account
    assert chat_account.intent(text) is None


def test_account_answer_needs_no_generation(monkeypatch):
    # "Any invitations?" has no career word. It must not be refused as off topic.
    reply, asked = _ask(monkeypatch, "Any invitations?", ctx=_person(account=("invitations", "No company has invited you yet.")))
    assert reply == "No company has invited you yet." and not asked


@pytest.mark.parametrize("text,topic,subjects", [
    ("What is a REST API?", "concept", ("REST API",)), ("Give me 3 SQL interview questions", "questions", ("SQL",)),
    ("Explain the difference between a list and a tuple in Python", "concept", ("Python", "list", "tuple")),
    ("Write a cover letter for a Python developer", "cover_letter", ("Python",)), ("How long should my resume be?", "resume_length", ()),
    ("I have a gap of one year, how do I explain it?", "gap", ()), ("What questions should I ask the interviewer?", "ask_interviewer", ()),
])
def test_advice_is_about_the_question(monkeypatch, text, topic, subjects):
    _, asked = _ask(monkeypatch, text)
    assert asked == [(topic, subjects)]


def test_general_advice_does_not_start_with_unrelated_facts(monkeypatch):
    ctx = _person(profile_skills=["Python"], practice=["Aptitude practice: 0%"], resume_text="Built a service in Python for forty users.")
    for text in ("How do I prepare for an HR interview?", "What salary should I ask for?", "What is a REST API?"):
        reply, _ = _ask(monkeypatch, text, ctx=ctx)
        assert reply == "ADVICE", text


def test_follow_up_and_language_only_send_fixed_words():
    from app.services.rag_chat import answer_style
    talk = _conversation(("user", "How do I prepare for an interview?"), ("assistant", "ADVICE"), ("user", "Give me an example CanaryX"))
    assert "do not repeat" in answer_style(talk)[0] and "CanaryX" not in str(answer_style(talk))
    assert "Hinglish" in answer_style(_conversation(("user", "mujhe interview ke liye kya padhna chahiye")))[0]


def test_silent_service_is_asked_again_then_replaced_by_a_guide(monkeypatch):
    from app.services import rag_chat
    from app.services.ai.provider import AIUnavailableError
    waits, answers = [], [None, "Second try."]

    class Provider:
        def generate_text(self, *a, **k):
            text = answers.pop(0) if answers else None
            if text is None:
                raise AIUnavailableError("timed out")
            return text

        def close(self):
            pass
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test")
    monkeypatch.setattr(rag_chat, "_REMEMBERED", {})
    monkeypatch.setattr(rag_chat, "build_ai_provider", lambda settings: waits.append(settings.timeout_seconds) or Provider())
    ask = lambda text: generate_chat_reply(_person(), _conversation(("user", text)))
    first = ask("What salary should I ask for?")
    assert first["reply"] == "Second try." and first["generated_by"] == "llm" and len(waits) == 2
    again = ask("What salary should I ask for?")     # Nothing answers now. The earlier advice is still good.
    assert again["reply"] == "Second try." and again["notice"] is None
    other = ask("How do I introduce myself?")
    assert other["generated_by"] == "fallback" and other["notice"] == rag_chat.GUIDE_NOTICE and "90 seconds" in other["reply"]
    assert sum(rag_chat._WAITS) <= 20


def test_plural_asks_for_every_application(monkeypatch):
    from app.services import chat_account
    seen = []
    monkeypatch.setitem(chat_account.READ, "applications", lambda db, user, application: seen.append(application) or "LIST")
    chat_account.answer(None, None, "What is the status of my applications?", "ONE")
    chat_account.answer(None, None, "What is the status of this application?", "ONE")
    assert seen == [None, "ONE"]
