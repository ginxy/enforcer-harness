"""Engine-owned HTTP kernel. Routes exist only for endpoints declared in the map."""

from __future__ import annotations

import importlib
import json
import re
import sys
import traceback
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from app.generated import model

MAX_BODY = 1_000_000


class ApiError(Exception):
    status = 500
    code = "internal"

    def __init__(self, message: str = "", field: str | None = None):
        super().__init__(message or self.code)
        self.message = message or self.code
        self.field = field

    def body(self) -> dict:
        error = {"code": self.code, "message": self.message}
        if self.field is not None:
            error["field"] = self.field
        return {"error": error}


class Unauthenticated(ApiError):
    status = 401
    code = "unauthenticated"


class NotFound(ApiError):
    status = 404
    code = "not_found"


class MethodNotAllowed(ApiError):
    status = 405
    code = "method_not_allowed"


class ValidationFailed(ApiError):
    status = 422
    code = "validation_failed"

    def __init__(self, field: str, message: str = ""):
        super().__init__(message or f"invalid {field}", field)


class Frozen(ApiError):
    status = 409
    code = "frozen"


class InvalidTransition(ApiError):
    status = 409
    code = "invalid_transition"


class Conflict(ApiError):
    status = 409
    code = "conflict"


@dataclass
class Request:
    endpoint: str
    user: str
    params: dict[str, str]
    query: dict[str, str]
    raw: bytes = b""
    _body: object = field(default=None, repr=False)

    @property
    def body(self) -> dict:
        """The JSON object body. Parsed lazily so existence checks can run first."""
        if self._body is None:
            try:
                value = json.loads(self.raw or b"{}")
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ValidationFailed("body", "malformed JSON") from None
            if not isinstance(value, dict):
                raise ValidationFailed("body", "expected a JSON object")
            self._body = value
        return self._body


@dataclass
class Response:
    status: int
    body: object = None


def ok(body: object) -> Response:
    return Response(200, body)


def created(body: object) -> Response:
    return Response(201, body)


def no_content() -> Response:
    return Response(204, None)


@dataclass
class Route:
    endpoint: str
    method: str
    path: str
    module: str
    handler: object
    pattern: re.Pattern
    literals: int


_ROUTES: dict[str, Route] = {}


def _compile(path: str) -> tuple[re.Pattern, int]:
    parts, literals = [], 0
    for segment in path.strip("/").split("/"):
        match = re.fullmatch(r"\{([a-z][a-z0-9_]*)\}", segment)
        if match:
            parts.append(f"(?P<{match.group(1)}>[^/]+)")
        else:
            parts.append(re.escape(segment))
            literals += 1
    return re.compile("^/" + "/".join(parts) + "$"), literals


def endpoint(endpoint_id: str):
    """Register the handler for a declared endpoint id (method and path come from the map)."""
    spec = model.ENDPOINTS.get(endpoint_id)
    if spec is None:
        raise RuntimeError(f"Endpoint {endpoint_id!r} is not declared in the active map.")

    def register(handler):
        if endpoint_id in _ROUTES:
            raise RuntimeError(f"Endpoint {endpoint_id!r} is registered twice.")
        pattern, literals = _compile(spec["path"])
        _ROUTES[endpoint_id] = Route(
            endpoint_id,
            spec["method"],
            spec["path"],
            handler.__module__,
            handler,
            pattern,
            literals,
        )
        return handler

    return register


def load_features() -> None:
    for feature in model.FEATURES:
        name = f"app.features.{feature.replace('-', '_')}.routes"
        try:
            importlib.import_module(name)
        except ModuleNotFoundError as exc:
            if exc.name not in {name, name.rsplit(".", 1)[0]}:
                raise


def routes() -> list[dict]:
    load_features()
    return sorted(
        (
            {"id": r.endpoint, "method": r.method, "path": r.path, "module": r.module}
            for r in _ROUTES.values()
        ),
        key=lambda item: item["id"],
    )


def _match(method: str, path: str) -> tuple[Route, dict[str, str]]:
    found = []
    for route in _ROUTES.values():
        match = route.pattern.match(path)
        if match:
            found.append((route, {k: unquote(v) for k, v in match.groupdict().items()}))
    if not found:
        raise NotFound("no such route")
    same = [item for item in found if item[0].method == method]
    if not same:
        raise MethodNotAllowed("method not allowed")
    same.sort(key=lambda item: -item[0].literals)
    return same[0]


def dispatch(method: str, target: str, headers: dict[str, str], raw: bytes) -> Response:
    url = urlsplit(target)
    if url.path == "/__health":
        return ok({"status": "ok"})
    try:
        route, params = _match(method, url.path)
        user = headers.get(model.IDENTITY_HEADER.lower(), "").strip()
        if not user:
            raise Unauthenticated("missing identity")
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        result = route.handler(Request(route.endpoint, user, params, query, raw))
        if not isinstance(result, Response):
            raise TypeError(f"{route.endpoint} returned {type(result).__name__}, not Response")
        return result
    except ApiError as error:
        return Response(error.status, error.body())
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return Response(500, ApiError("internal error").body())


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _serve(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            response = Response(413, {"error": {"code": "too_large", "message": "body too large"}})
            raw = b""
        else:
            raw = self.rfile.read(length) if length else b""
            headers = {key.lower(): value for key, value in self.headers.items()}
            response = dispatch(self.command, self.path, headers, raw)
        payload = b"" if response.body is None else json.dumps(response.body).encode()
        self.send_response(response.status)
        if response.body is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = _serve

    def log_message(self, *_):
        pass


def make_server(port: int = 0) -> ThreadingHTTPServer:
    load_features()
    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    server.daemon_threads = True
    return server
