"""Engine-owned in-process test client. Tests import only this module from app."""

from __future__ import annotations

import http.client
import json
import threading
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlencode

from app.core import db
from app.core import http as kernel
from app.generated import model


@dataclass
class Result:
    status: int
    body: object


class Client:
    """A fresh app on a private database. `call(endpoint_id, user=..., ...)` resolves paths."""

    def __init__(self, database: Path):
        db.configure(database)
        db.migrate()
        self._server = kernel.make_server(0)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": 0.01},  # shutdown() waits up to one poll per test
            daemon=True,
        )
        self._thread.start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def request(
        self,
        method: str,
        path: str,
        *,
        user: str | None = None,
        body: object = None,
        query: dict | None = None,
    ) -> Result:
        if query:
            path += "?" + urlencode(query)
        headers = {model.IDENTITY_HEADER: user} if user else {}
        data = None if body is None else json.dumps(body).encode()
        if data is not None:
            headers["Content-Type"] = "application/json"
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request(method, path, body=data, headers=headers)
            response = connection.getresponse()
            raw = response.read()
            return Result(response.status, json.loads(raw) if raw else None)
        finally:
            connection.close()

    def call(
        self,
        endpoint: str,
        *,
        user: str | None = None,
        params: dict | None = None,
        body: object = None,
        query: dict | None = None,
    ) -> Result:
        """Invoke a declared endpoint by id: call("tasks.get", user="ann", params={"task": t})."""
        spec = model.ENDPOINTS[endpoint]
        path = spec["path"]
        for name, value in (params or {}).items():
            path = path.replace("{" + name + "}", quote(str(value), safe=""))
        return self.request(spec["method"], path, user=user, body=body, query=query)
