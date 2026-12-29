# pyrefly: ignore [missing-import]
from fastapi import FastAPI, Depends
from app.assessment_capacity import assessment_capacity, scheduling_capacity
# pyrefly: ignore [missing-import]
from fastapi.middleware.cors import CORSMiddleware
import logging

# Load environment variables before importing any module that reads them,
# anchored to the project root so it works regardless of the working directory.
from app.config import load_env, cors_origins, production, production_problems

load_env()

from app.bootstrap import prepare
from app.database import engine
from app import models
from app.routes import (
    job_ranking,
    skill_verification,
    relevance_reviews,
    auth_routes,
    account_security,
    account_settings,
    companies,
    jobs,
    applications,
    interviews,
    interview_scheduling,
    profile,
    admin,
    chat,
    mock_interviews,
    mcq_assessments,
    coding_tests,
    aptitude_tests,
    video_interviews,
    notifications,
    company_assessments,
    candidate_assessments,
    candidate_assessment_start,
    candidate_assessment_answer,
    company_assessment_questions,
    company_assessment_results,
    code_similarity,
    roadmap,
    adaptive_learning,
    projects,
    resume_workspace,
    job_discovery,
    hiring_company,
    hiring_candidate,
    executions,
    admin_execution,
    health,
)

from app.execution import observe, runtime

observe.logs()

from app.services import semantic_matcher
from app.services.ml_worker import lifespan as ml_lifespan

from app.background import inline, threads
from app.execution import metrics
from contextlib import asynccontextmanager
from threading import Event
import asyncio


@asynccontextmanager
async def lifespan(app):
    if production() and (problems := production_problems()):
        raise RuntimeError("The server did not start. Correct these settings:\n- " + "\n- ".join(problems))
    # Only a starting server may change the schema, and never ahead of a pending migration.
    await asyncio.to_thread(prepare,engine,models.Base.metadata)
    semantic_matcher.preload()
    if not inline():
        # Another process does the background work: python -m app.background
        await asyncio.to_thread(runtime.start)
        try:
            yield
        finally:
            await asyncio.to_thread(runtime.stop)
        return
    async with ml_lifespan(app):
        stop = Event()
        workers = threads(stop)
        for worker in workers:
            worker.start()
        try:
            await asyncio.to_thread(runtime.start)
            yield
        finally:
            await asyncio.to_thread(runtime.stop)
            stop.set()
            for worker in workers:
                await asyncio.to_thread(worker.join,35)


# The API's own documentation pages are for developers. A public server does not show them.
app = FastAPI(lifespan=lifespan, **(dict(docs_url=None, redoc_url=None, openapi_url=None) if production() else {}))
app.add_middleware(metrics.Middleware)

# Enable CORS (VERY IMPORTANT for frontend connection)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After", "X-Request-ID"],
)

# Include routes
app.include_router(auth_routes.router)
app.include_router(account_security.router)
app.include_router(account_settings.router)
app.include_router(companies.router)
app.include_router(jobs.router)
app.include_router(job_ranking.router)
app.include_router(skill_verification.router)
app.include_router(relevance_reviews.router)
app.include_router(applications.router)
app.include_router(interviews.router, dependencies=[Depends(scheduling_capacity)])
app.include_router(interview_scheduling.router, dependencies=[Depends(scheduling_capacity)])
app.include_router(profile.router)
app.include_router(chat.router)
app.include_router(mock_interviews.router)
app.include_router(mcq_assessments.router)
app.include_router(coding_tests.router)
app.include_router(aptitude_tests.router)
app.include_router(video_interviews.router)
app.include_router(admin.router)
app.include_router(notifications.router)
app.include_router(company_assessments.router)
app.include_router(company_assessment_questions.router)
app.include_router(candidate_assessments.router, dependencies=[Depends(assessment_capacity)])
app.include_router(candidate_assessment_start.router, dependencies=[Depends(assessment_capacity)])
app.include_router(candidate_assessment_answer.router, dependencies=[Depends(assessment_capacity)])
app.include_router(company_assessment_results.router)
app.include_router(code_similarity.router)
app.include_router(roadmap.router)
app.include_router(adaptive_learning.router)
app.include_router(projects.router)
app.include_router(resume_workspace.router)
app.include_router(job_discovery.router)
app.include_router(hiring_candidate.router)
app.include_router(hiring_company.router)
app.include_router(executions.router)
app.include_router(admin_execution.router)
app.include_router(health.router)

@app.get("/")
def read_root():
    return {"message": "RecruitO backend running"}