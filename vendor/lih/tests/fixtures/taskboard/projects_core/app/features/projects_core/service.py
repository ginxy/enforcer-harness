from app.core import access, resources
from app.features.projects_core import store


def create(user: str, body: dict) -> dict:
    values = resources.payload("project", body, "create")
    return resources.represent("project", store.insert(user, values))


def owned(user: str, project_id: str) -> dict:
    return access.require_owner(store.get(project_id), user)


def get(user: str, project_id: str) -> dict:
    return resources.represent("project", owned(user, project_id))


def list_all(user: str) -> dict:
    return {"items": [resources.represent("project", row) for row in store.list_for(user)]}
