from __future__ import annotations

from concurrent.futures import Future
import queue
import threading
from typing import Any, Callable

from ..utils import logger


class MainThreadDispatcher:
    """Marshal background RPC calls onto the Kit update thread."""

    def __init__(self, timeout: float = 120.0) -> None:
        self._timeout = timeout
        self._queue: queue.Queue[tuple[Callable[..., Any], tuple[Any, ...], dict[str, Any], Future[Any]]] = queue.Queue()
        self._subscription: Any | None = None
        self._main_thread_id: int | None = None
        self._stopped = False

    def start(self) -> None:
        self._main_thread_id = threading.get_ident()
        self._stopped = False
        try:
            import omni.kit.app

            self._subscription = omni.kit.app.get_app().get_update_event_stream().create_subscription_to_pop(
                self._on_update, name="zilong.isaac_agent.rpc_dispatch"
            )
        except Exception as exc:
            logger.warn(f"failed to start main-thread dispatcher; RPC will call handlers directly: {exc}")
            self._subscription = None

    def stop(self) -> None:
        self._stopped = True
        self._subscription = None
        while True:
            try:
                _, _, _, future = self._queue.get_nowait()
            except queue.Empty:
                break
            if not future.done():
                future.set_exception(RuntimeError("dispatcher stopped"))

    def call(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        if self._subscription is None or threading.get_ident() == self._main_thread_id:
            return fn(*args, **kwargs)
        if self._stopped:
            raise RuntimeError("dispatcher is stopped")

        future: Future[Any] = Future()
        self._queue.put((fn, args, kwargs, future))
        return future.result(timeout=self._timeout)

    def _on_update(self, _event: Any) -> None:
        for _ in range(64):
            try:
                fn, args, kwargs, future = self._queue.get_nowait()
            except queue.Empty:
                return
            if future.done():
                continue
            try:
                future.set_result(fn(*args, **kwargs))
            except Exception as exc:
                future.set_exception(exc)
