"""API v1 router aggregator."""

from fastapi import APIRouter

from app.api.v1 import analytics, auth, companies, contacts, gtm, integrations, leads, outreach, pipeline, research

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(companies.router)
api_router.include_router(research.router)
api_router.include_router(leads.router)
api_router.include_router(contacts.router)
api_router.include_router(outreach.router)
api_router.include_router(pipeline.router)
api_router.include_router(integrations.router)
api_router.include_router(analytics.router)
api_router.include_router(gtm.router)
