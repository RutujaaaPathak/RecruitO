# pyrefly: ignore [missing-import]
from fastapi import FastAPI, Depends
from app.assessment_capacity import assessment_capacity, scheduling_capacity
# pyrefly: ignore [missing-import]
from fastapi.middleware.cors import CORSMiddleware
import logging

# Load environment variables before importing any module that reads them,
# anchored to the project root so it works regardless of the working directory.
from app.config import load_env, cors_origins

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
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(name)-20s  %(levelname)-7s  %(message)s",
)
logging.getLogger("recruito").setLevel(logging.INFO)

from app.services.ml_worker import lifespan as ml_lifespan

from app.services.recruitment_scheduler import tick as data_tick
from app.services.ml_worker import loop
from contextlib import asynccontextmanager
from threading import Event, Thread
import asyncio


@asynccontextmanager
async def lifespan(app):
    # Only a starting server may change the schema, and never ahead of a pending migration.
    await asyncio.to_thread(prepare,engine,models.Base.metadata)
    async with ml_lifespan(app):
        stop = Event()
        worker = Thread(target=loop,args=(stop,data_tick,5),daemon=True,name="recruitment-etl")
        worker.start()
        try:
            yield
        finally:
            stop.set()
            await asyncio.to_thread(worker.join,35)


app = FastAPI(lifespan=lifespan)

# Enable CORS (VERY IMPORTANT for frontend connection)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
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

@app.get("/")
def read_root():
    return {"message": "RecruitO backend running"}