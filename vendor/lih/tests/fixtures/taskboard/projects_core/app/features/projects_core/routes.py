from app.core.http import created, endpoint, ok
from app.features.projects_core import service


@endpoint("projects.create")
def create(req):
    return created(service.create(req.user, req.body))


@endpoint("projects.get")
def get(req):
    return ok(service.get(req.user, req.params["project"]))


@endpoint("projects.list")
def list_all(req):
    return ok(service.list_all(req.user))
