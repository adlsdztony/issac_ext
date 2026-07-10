from __future__ import annotations

import os
import tempfile
import threading
import time
import traceback
from typing import Any

import omni.usd

from ..physics.physics_manager import PhysicsManager
from ..usd.scene_manager import SceneManager
from ..utils import logger


class IsaacBridgeAPI:
    """Thread-aware bridge surface exposed through the local RPC server."""

    def __init__(self) -> None:
        self.scene = SceneManager()
        self.physics = PhysicsManager(self.scene)
        self._lock = threading.RLock()
        self._last_context: dict[str, Any] | None = None
        self._last_tool_status = "Idle"

    def health(self) -> dict[str, Any]:
        with self._lock:
            return {
                "ok": True,
                "service": "zilong.isaac_agent",
                "stage_open": self.scene.get_stage() is not None,
                "selected_objects": self.scene.get_selected_prim_paths(),
                "tool_status": self._last_tool_status,
            }

    def get_scene(self) -> dict[str, Any]:
        with self._lock:
            return {
                "stage": self.scene.get_stage_summary(),
                "selected_objects": self.scene.get_selected_prim_paths(),
                "selected_object_info": self.scene.get_selected_prims(),
                "hierarchy": self.scene.get_scene_hierarchy(),
                "current_context": self.get_current_context(refresh=False),
            }

    def get_object(self, path: str) -> dict[str, Any]:
        with self._lock:
            info = self.scene.get_prim_info(path)
            info["physics_info"] = self.physics.get_physics_info(path)
            return info

    def modify_object(self, request: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            operation = str(request.get("operation", "")).strip()
            value = request.get("value") or {}
            path = request.get("path")
            if operation != "create_xform" and not path:
                raise ValueError("path is required")

            self._last_tool_status = f"Running object operation: {operation}"
            if operation == "set_transform":
                result = self.scene.set_transform(path, value)
            elif operation == "rename":
                new_name = value.get("new_name") or request.get("new_name")
                if not new_name:
                    raise ValueError("new_name is required")
                result = self.scene.rename_prim(path, str(new_name))
            elif operation == "create_xform":
                parent = request.get("parent") or value.get("parent") or path or "/World"
                name = request.get("name") or value.get("name")
                if not name:
                    raise ValueError("name is required")
                result = self.scene.create_xform(str(parent), str(name))
            elif operation == "duplicate":
                result = self.scene.duplicate_prim(path)
            else:
                raise ValueError(f"unsupported object operation: {operation}")

            self._last_tool_status = f"Completed object operation: {operation}"
            return {"ok": True, "operation": operation, "result": result}

    def set_collider(self, request: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            path = request.get("path")
            mode = request.get("mode")
            if not path:
                raise ValueError("path is required")
            if not mode:
                raise ValueError("mode is required")
            self._last_tool_status = f"Setting collider {mode} on {path}"
            result = self.physics.set_collider_type(str(path), str(mode))
            self._last_tool_status = "Collider update complete"
            return {"ok": True, "result": result}

    def add_rigidbody(self, request: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            path = request.get("path")
            if not path:
                raise ValueError("path is required")
            result = self.physics.add_rigidbody(str(path), bool(request.get("kinematic", False)))
            return {"ok": True, "result": result}

    def remove_rigidbody(self, request: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            path = request.get("path")
            if not path:
                raise ValueError("path is required")
            result = self.physics.remove_rigidbody(str(path))
            return {"ok": True, "result": result}

    def get_simulation_state(self) -> dict[str, Any]:
        with self._lock:
            timeline_state = self._timeline_state()
            object_transforms = {}
            for path in self.scene.get_selected_prim_paths():
                try:
                    object_transforms[path] = self.scene.get_transform(path)
                except Exception as exc:
                    object_transforms[path] = {"error": str(exc)}
            return {
                "time": timeline_state.get("current_time"),
                "fps": timeline_state.get("time_codes_per_second"),
                "timeline": timeline_state,
                "selected_object_transforms": object_transforms,
                "velocities": self._selected_velocities(),
                "contacts": self._contacts_if_available(),
            }

    def run_simulation(self, request: dict[str, Any]) -> dict[str, Any]:
        seconds = float(request.get("seconds", 0.0))
        if seconds <= 0:
            raise ValueError("seconds must be greater than 0")

        self._last_tool_status = f"Running simulation for {seconds:g}s"
        self.start_simulation()
        time.sleep(seconds)
        return {"ok": True, "seconds": seconds, "state": self.pause_simulation()["state"]}

    def start_simulation(self) -> dict[str, Any]:
        timeline = self._timeline()
        if timeline is None:
            raise RuntimeError("omni.timeline is unavailable")

        timeline.play()
        self._last_tool_status = "Simulation running"
        return {"ok": True, "state": self.get_simulation_state()}

    def pause_simulation(self) -> dict[str, Any]:
        timeline = self._timeline()
        if timeline is None:
            raise RuntimeError("omni.timeline is unavailable")
        timeline.pause()
        self._last_tool_status = "Simulation paused"
        return {"ok": True, "state": self.get_simulation_state()}

    def capture_viewport(self, output_path: str | None = None) -> dict[str, Any]:
        if not output_path:
            output_path = os.path.join(tempfile.gettempdir(), f"isaac_agent_viewport_{int(time.time())}.png")
        try:
            import omni.kit.renderer_capture

            capture = omni.kit.renderer_capture.acquire_renderer_capture_interface()
            capture.capture_next_frame_swapchain(output_path)
            return {"ok": True, "status": "scheduled", "path": output_path}
        except Exception as exc:
            return {"ok": False, "status": "unsupported", "error": str(exc), "path": output_path}

    def run_python_script(self, request: dict[str, Any]) -> dict[str, Any]:
        code = request.get("code")
        script_path = request.get("script_path") or request.get("path")
        argv = request.get("argv")

        if script_path:
            script_path = os.path.abspath(os.path.expanduser(str(script_path)))
            with open(script_path, "r", encoding="utf-8") as script_file:
                code = script_file.read()

        if not code or not str(code).strip():
            raise ValueError("provide code or script_path")

        self._last_tool_status = f"Running Python script: {script_path or '<inline>'}"
        started = time.monotonic()

        import contextlib
        import io
        import sys

        stdout = io.StringIO()
        stderr = io.StringIO()
        old_argv = sys.argv[:]
        sys.argv = [script_path or "<isaac-agent-inline>", *(argv or [])]
        namespace: dict[str, Any] = {
            "__name__": "__main__",
            "__file__": script_path or "<isaac-agent-inline>",
            "api": self,
            "scene": self.scene,
            "physics": self.physics,
        }

        try:
            compiled = compile(str(code), script_path or "<isaac-agent-inline>", "exec")
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                exec(compiled, namespace, namespace)
            ok = True
            error = None
        except Exception:
            ok = False
            error = traceback.format_exc()
            stderr.write(error)
        finally:
            sys.argv = old_argv

        duration = time.monotonic() - started
        self._last_tool_status = "Python script complete" if ok else "Python script failed"
        return {
            "ok": ok,
            "script_path": script_path,
            "duration_seconds": duration,
            "stdout": stdout.getvalue(),
            "stderr": stderr.getvalue(),
            "result": self._script_result_to_json(namespace.get("result")),
            "error": error,
        }

    def get_robot_state(self) -> dict[str, Any]:
        with self._lock:
            stage = self.scene.get_stage()
            if stage is None:
                return {"robots": []}

            robots = []
            for path in self.scene.get_selected_prim_paths():
                try:
                    articulation = self.scene.get_articulation_info(path)
                    if articulation["summary"] != "none":
                        robots.append({"path": path, "articulation": articulation, "transform": self.scene.get_transform(path)})
                except Exception as exc:
                    robots.append({"path": path, "error": str(exc)})
            return {"robots": robots}

    def generate_context(self, path: str | None = None, source: str = "selection") -> dict[str, Any]:
        with self._lock:
            if not path:
                selected = self.scene.get_selected_prim_paths()
                path = selected[0] if selected else None
            if not path:
                context = {"source": source, "path": None, "summary_text": "No prim is selected.", "object": None}
            else:
                obj = self.get_object(path)
                context = {"source": source, "path": path, "summary_text": self._format_object_context(obj), "object": obj}
            self._last_context = context
            return context

    def get_current_context(self, refresh: bool = True) -> dict[str, Any] | None:
        if refresh and self._last_context is None:
            return self.generate_context()
        return self._last_context

    def set_tool_status(self, status: str) -> None:
        self._last_tool_status = status

    def get_tool_status(self) -> str:
        return self._last_tool_status

    def _format_object_context(self, obj: dict[str, Any]) -> str:
        mesh = obj.get("mesh_info", {})
        physics = obj.get("physics_info", {})
        collider = physics.get("collider", {})
        collider_modes = [
            item.get("approximation") or ("collision" if item.get("collision_api") else "none")
            for item in collider.get("colliders", [])
        ]
        rigidbody = physics.get("rigidbody", {})
        articulation = physics.get("articulation", obj.get("articulation_info", {}))
        hierarchy_lines = self._format_hierarchy(obj)

        return "\n".join(
            [
                "Object Summary:",
                "",
                f"Path: {obj.get('path')}",
                f"Type: {obj.get('type') or 'unknown'}",
                "",
                "Hierarchy:",
                *hierarchy_lines,
                "",
                "Geometry:",
                f"Meshes: {mesh.get('mesh_count', 0)}",
                f"Triangles: {mesh.get('triangles_estimate', 0)}",
                "",
                "Physics:",
                f"RigidBody: {bool(rigidbody.get('rigid_body'))}",
                f"Collider: {', '.join(collider_modes) if collider_modes else 'none'}",
                "",
                "Articulation:",
                articulation.get("summary", "none"),
            ]
        )

    def _format_hierarchy(self, obj: dict[str, Any]) -> list[str]:
        root = obj.get("name") or obj.get("path", "").split("/")[-1] or "/"
        lines = [str(root)]
        for child in obj.get("children", [])[:20]:
            lines.append(f" |- {child.get('name')} ({child.get('type') or 'Prim'})")
        if len(obj.get("children", [])) > 20:
            lines.append(f" |- ... {len(obj.get('children', [])) - 20} more")
        return lines

    def _timeline(self) -> Any | None:
        try:
            import omni.timeline

            return omni.timeline.get_timeline_interface()
        except Exception:
            return None

    def _timeline_state(self) -> dict[str, Any]:
        timeline = self._timeline()
        if timeline is None:
            return {"available": False}
        state = {"available": True}
        for key, method_name in (
            ("playing", "is_playing"),
            ("stopped", "is_stopped"),
            ("current_time", "get_current_time"),
            ("start_time", "get_start_time"),
            ("end_time", "get_end_time"),
            ("time_codes_per_second", "get_time_codes_per_second"),
        ):
            try:
                state[key] = getattr(timeline, method_name)()
            except Exception:
                state[key] = None
        return state

    def _selected_velocities(self) -> dict[str, Any]:
        velocities = {}
        for path in self.scene.get_selected_prim_paths():
            try:
                velocities[path] = self.physics.get_rigidbody_info(path)
            except Exception as exc:
                velocities[path] = {"error": str(exc)}
        return velocities

    def _contacts_if_available(self) -> dict[str, Any]:
        try:
            from omni.physx import get_physx_simulation_interface

            interface = get_physx_simulation_interface()
            return {"available": interface is not None, "note": "Contact stream access is Isaac build dependent."}
        except Exception:
            return {"available": False, "note": "PhysX contact query interface is unavailable in this runtime."}

    def _script_result_to_json(self, value: Any) -> Any:
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, dict):
            return {str(key): self._script_result_to_json(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [self._script_result_to_json(item) for item in value]
        try:
            return str(value)
        except Exception:
            return "<unrepresentable>"
