from __future__ import annotations

import carb
import carb.settings
import omni.ext

from .bridge.api import IsaacBridgeAPI
from .bridge.dispatcher import MainThreadDispatcher
from .bridge.rpc_server import RpcServer
from .utils import logger


class Extension(omni.ext.IExt):
    """Background-only HTTP bridge between Isaac Sim and MCP clients."""

    def on_startup(self, ext_id: str) -> None:
        self._ext_id = ext_id
        self._api = IsaacBridgeAPI()
        self._dispatcher = MainThreadDispatcher()
        self._dispatcher.start()
        self._rpc_server = RpcServer(
            self._api,
            host=self._get_rpc_host(),
            port=self._get_rpc_port(),
            dispatcher=self._dispatcher,
        )

        self._rpc_server.start()
        logger.info("bridge startup complete")

    def on_shutdown(self) -> None:
        if getattr(self, "_rpc_server", None) is not None:
            self._rpc_server.stop()
        if getattr(self, "_dispatcher", None) is not None:
            self._dispatcher.stop()
        logger.info("bridge shutdown complete")

    def _get_rpc_host(self) -> str:
        settings = carb.settings.get_settings()
        return settings.get("/exts/zilong.isaac_agent/rpc/host") or "127.0.0.1"

    def _get_rpc_port(self) -> int:
        settings = carb.settings.get_settings()
        return int(settings.get("/exts/zilong.isaac_agent/rpc/port") or 8765)
