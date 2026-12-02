from fastapi import APIRouter, Request

from app.cases.api import CaseRoute
from app.cases.models import ReviewDraft
from app.goals.models import GoalAction, GoalRequest, GoalResearch


def create_goal_router(service, accounts):
    router = APIRouter(prefix="/goals", route_class=CaseRoute)

    @router.get("/capabilities")
    def capabilities(request: Request):
        accounts.require(request)
        return {"services": list(service.capabilities().values())}

    @router.get("")
    def list_goals(request: Request):
        return {"goals": service.store.list(accounts.require(request))}

    @router.post("", status_code=201)
    def create(payload: GoalRequest, request: Request):
        owner = accounts.require(request)
        if payload.search_official and (service.official_search or service.planner_gateway):
            accounts.limit_auth(owner.id, "hosted_goals")
        return service.create(owner, payload)

    @router.get("/{goal_id}")
    def view(goal_id: str, request: Request):
        return service.refresh(accounts.require(request), goal_id)

    @router.post("/{goal_id}/sandbox")
    def sandbox(goal_id: str, payload: ReviewDraft, request: Request):
        return service.enable_sandbox(accounts.require(request), goal_id, payload.expected_revision)

    @router.post("/{goal_id}/state")
    def control(goal_id: str, payload: GoalAction, request: Request):
        return service.control(accounts.require(request), goal_id, payload)

    @router.post("/{goal_id}/research")
    def research(goal_id: str, payload: GoalResearch, request: Request):
        owner = accounts.require(request)
        if service.official_search:
            accounts.limit_auth(owner.id, "hosted_goals")
        return service.research(owner, goal_id, payload)

    @router.post("/{goal_id}/tasks/{key}/confirm")
    def confirm(goal_id: str, key: str, payload: ReviewDraft, request: Request):
        return service.finish_task(accounts.require(request), goal_id, key, payload.expected_revision)

    return router
