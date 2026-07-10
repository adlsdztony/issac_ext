from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .api import IsaacBridgeAPI
from .dispatcher import MainThreadDispatcher
from ..utils import logger


class IsaacAgentHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


class RpcServer:
    """Small JSON HTTP bridge hosted by the Isaac extension.

    This deliberately avoids uvicorn/asyncio inside Isaac Sim. Kit already owns
    the main asyncio loop, and starting another server loop during extension
    startup can break omni.kit.async_engine.
    """

    def __init__(
        self,
        api: IsaacBridgeAPI,
        host: str = "127.0.0.1",
        port: int = 8765,
        dispatcher: MainThreadDispatcher | None = None,
    ) -> None:
        self._api = api
        self._host = host
        self._port = int(port)
        self._dispatcher = dispatcher
        self._server: IsaacAgentHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        return f"http://{self._host}:{self._port}"

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return

        try:
            handler = self._make_handler()
            self._server = IsaacAgentHTTPServer((self._host, self._port), handler)
            self._thread = threading.Thread(target=self._server.serve_forever, name="zilong.isaac_agent.rpc", daemon=True)
            self._thread.start()
            logger.info(f"RPC bridge listening on {self.url}")
        except OSError as exc:
            self._server = None
            self._thread = None
            logger.error(f"failed to start RPC bridge on {self.url}: {exc}")

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        self._server = None
        logger.info("RPC bridge stopped")

    def _make_handler(self) -> type[BaseHTTPRequestHandler]:
        outer = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "ZilongIsaacAgentHTTP/0.1"

            def do_GET(self) -> None:
                outer._handle(self, "GET")

            def do_POST(self) -> None:
                outer._handle(self, "POST")

            def do_DELETE(self) -> None:
                outer._handle(self, "DELETE")

            def log_message(self, _format: str, *_args: Any) -> None:
                return

        return Handler

    def _handle(self, request: BaseHTTPRequestHandler, method: str) -> None:
        parsed = urlparse(request.path)
        path = parsed.path.rstrip("/") or "/"
        query = parse_qs(parsed.query)

        try:
            body = self._read_json_body(request)
            result = self._route(method, path, query, body)
            self._write_json(request, 200, result)
        except ValueError as exc:
            self._write_json(request, 400, {"detail": str(exc)})
        except KeyError as exc:
            self._write_json(request, 404, {"detail": str(exc)})
        except Exception as exc:
            logger.exception("RPC handler failed", exc)
            self._write_json(request, 500, {"detail": str(exc)})

    def _route(self, method: str, path: str, query: dict[str, list[str]], body: dict[str, Any]) -> Any:
        if method == "GET" and path == "/health":
            return self._call(self._api.health)
        if method == "GET" and path == "/scene":
            return self._call(self._api.get_scene)
        if method == "GET" and path == "/object":
            return self._call(self._api.get_object, self._query_required(query, "path"))
        if method == "GET" and path.startswith("/object/"):
            return self._call(self._api.get_object, self._normalize_prim_path(path.removeprefix("/object/")))
        if method == "POST" and path == "/modify/object":
            return self._call(self._api.modify_object, body)
        if method == "POST" and path == "/physics/collider":
            return self._call(self._api.set_collider, body)
        if method == "POST" and path == "/physics/rigidbody":
            return self._call(self._api.add_rigidbody, body)
        if method == "DELETE" and path == "/physics/rigidbody":
            return self._call(self._api.remove_rigidbody, body)
        if method == "POST" and path == "/simulation/run":
            return self._run_simulation(body)
        if method == "POST" and path == "/simulation/pause":
            return self._call(self._api.pause_simulation)
        if method == "GET" and path == "/simulation/state":
            return self._call(self._api.get_simulation_state)
        if method == "POST" and path == "/viewport/capture":
            return self._call(self._api.capture_viewport, body.get("output_path"))
        if method == "POST" and path in {"/python/run", "/script/run"}:
            return self._call(self._api.run_python_script, body)
        if method == "GET" and path == "/robot/state":
            return self._call(self._api.get_robot_state)
        if method == "GET" and path == "/context/current":
            return self._call(self._api.get_current_context)
        if method == "POST" and path == "/context/generate":
            return self._call(self._api.generate_context, body.get("path"), body.get("source", "rpc"))
        raise KeyError(f"unknown endpoint: {method} {path}")

    def _run_simulation(self, body: dict[str, Any]) -> dict[str, Any]:
        seconds = float(body.get("seconds", 0.0))
        if seconds <= 0:
            raise ValueError("seconds must be greater than 0")

        if self._dispatcher is None:
            return self._api.run_simulation(body)

        self._dispatcher.call(self._api.start_simulation)
        time.sleep(seconds)
        state = self._dispatcher.call(self._api.pause_simulation)["state"]
        return {"ok": True, "seconds": seconds, "state": state}

    def _call(self, handler: Any, *args: Any, **kwargs: Any) -> Any:
        if self._dispatcher is not None:
            return self._dispatcher.call(handler, *args, **kwargs)
        return handler(*args, **kwargs)

    def _read_json_body(self, request: BaseHTTPRequestHandler) -> dict[str, Any]:
        length = int(request.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = request.rfile.read(length)
        if not raw:
            return {}
        try:
            payload = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSON body: {exc}") from exc
        if payload is None:
            return {}
        if not isinstance(payload, dict):
            raise ValueError("JSON body must be an object")
        return payload

    def _write_json(self, request: BaseHTTPRequestHandler, status: int, payload: Any) -> None:
        data = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        request.send_response(status)
        request.send_header("Content-Type", "application/json; charset=utf-8")
        request.send_header("Content-Length", str(len(data)))
        request.end_headers()
        request.wfile.write(data)

    def _query_required(self, query: dict[str, list[str]], key: str) -> str:
        values = query.get(key)
        if not values or values[0] == "":
            raise ValueError(f"missing query parameter: {key}")
        return values[0]

    def _normalize_prim_path(self, prim_path: str) -> str:
        path = "/" + unquote(prim_path).lstrip("/")
        return path.replace("//", "/")
