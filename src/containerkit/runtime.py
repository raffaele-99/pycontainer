from __future__ import annotations

import json
import shutil
import socket
import subprocess
import sys
from dataclasses import dataclass

from .models import ContainerInfo, Mount, RunOptions

# Lazy import to avoid hard dependency on docker-py
_DockerAPI = None

APPLE_HOST_ALIAS = "host.container.internal"
DOCKER_HOST_ALIAS = "host.docker.internal"


class ContainerRuntimeError(RuntimeError):
    """Raised when a container runtime is unavailable or misconfigured."""


@dataclass
class Runtime:
    """A resolved container runtime that can build and execute commands."""

    name: str  # "apple" or "docker"

    @property
    def binary(self) -> str:
        return "container" if self.name == "apple" else "docker"

    @property
    def host_alias(self) -> str:
        """The default hostname for reaching the host from inside a container."""
        if self.name == "docker":
            return DOCKER_HOST_ALIAS
        return APPLE_HOST_ALIAS

    def resolve_host_alias(self, alias: str | None = None) -> str:
        """Resolve a host alias, auto-converting between runtimes if needed."""
        if not alias:
            return self.host_alias
        if self.name == "docker" and alias == APPLE_HOST_ALIAS:
            return DOCKER_HOST_ALIAS
        if self.name == "apple" and alias == DOCKER_HOST_ALIAS:
            return APPLE_HOST_ALIAS
        return alias

    def build_run_command(
        self,
        image: str,
        command: list[str] | None = None,
        options: RunOptions | None = None,
    ) -> list[str]:
        """Build a full ``run`` command line for this runtime."""
        opts = options or RunOptions()
        cmd = [self.binary, "run"]

        if opts.name:
            cmd.extend(["--name", opts.name])
        if opts.remove:
            cmd.append("--rm")
        if opts.interactive:
            cmd.append("-i")
        if opts.tty:
            cmd.append("-t")
        if opts.env_file:
            cmd.extend(["--env-file", opts.env_file])
        for key, val in opts.env.items():
            cmd.extend(["-e", f"{key}={val}"])
        if opts.cpus:
            cmd.extend(["--cpus", opts.cpus])
        if opts.memory:
            cmd.extend(["--memory", opts.memory])
        if opts.network:
            cmd.extend(["--network", opts.network])
        if opts.workdir:
            cmd.extend(["--workdir", opts.workdir])

        if self.name == "docker":
            cmd.extend(self._docker_host_args(opts))

        self._append_mounts(cmd, opts.mounts)
        cmd.extend(opts.extra_args)
        cmd.append(image)
        if command:
            cmd.extend(command)
        return cmd

    def run(
        self,
        image: str,
        command: list[str] | None = None,
        options: RunOptions | None = None,
        **subprocess_kwargs,
    ) -> subprocess.CompletedProcess:
        """Build and execute a container run command."""
        cmd = self.build_run_command(image, command, options)
        return subprocess.run(cmd, **subprocess_kwargs)

    def build_exec_command(
        self,
        container: str,
        command: list[str],
        *,
        interactive: bool = False,
        tty: bool = False,
        workdir: str | None = None,
        env: dict[str, str] | None = None,
    ) -> list[str]:
        """Build an ``exec`` command line for a running container."""
        cmd = [self.binary, "exec"]
        if interactive:
            cmd.append("-i")
        if tty:
            cmd.append("-t")
        if workdir:
            cmd.extend(["--workdir", workdir])
        for key, val in (env or {}).items():
            cmd.extend(["-e", f"{key}={val}"])
        cmd.append(container)
        cmd.extend(command)
        return cmd

    def build_build_command(
        self,
        tag: str,
        context: str = ".",
        *,
        file: str | None = None,
        extra_args: list[str] | None = None,
    ) -> list[str]:
        """Build a ``build`` command line."""
        cmd = [self.binary, "build", "-t", tag]
        if file:
            cmd.extend(["-f", file])
        if extra_args:
            cmd.extend(extra_args)
        cmd.append(context)
        return cmd

    def build_pull_command(self, image: str) -> list[str]:
        """Build a ``pull`` command line."""
        return [self.binary, "pull", image]

    def build_stop_command(self, container: str) -> list[str]:
        """Build a ``stop`` command line."""
        return [self.binary, "stop", container]

    def build_rm_command(self, container: str, *, force: bool = False) -> list[str]:
        """Build an ``rm`` command line."""
        cmd = [self.binary, "rm"]
        if force:
            cmd.append("-f")
        cmd.append(container)
        return cmd

    def build_list_command(
        self,
        *,
        all: bool = False,
        filters: dict[str, str] | None = None,
        format: str | None = None,
    ) -> list[str]:
        """Build a command line to list containers.

        Args:
            all: Include stopped containers (default: only running).
            filters: Key-value filters (e.g. ``{"label": "app=web", "status": "running"}``).
            format: Output format string (e.g. ``"json"`` or Docker Go templates).
        """
        if self.name == "apple":
            cmd = [self.binary, "list"]
            if format:
                cmd.extend(["--format", format])
            return cmd
        cmd = [self.binary, "ps"]
        if all:
            cmd.append("-a")
        if filters:
            for key, val in filters.items():
                cmd.extend(["--filter", f"{key}={val}"])
        if format:
            cmd.extend(["--format", format])
        return cmd

    def list(
        self,
        *,
        all: bool = False,
        filters: dict[str, str] | None = None,
        **subprocess_kwargs,
    ) -> list[ContainerInfo]:
        """List containers, returning parsed :class:`ContainerInfo` objects.

        For Docker, filtering is done natively via ``--filter`` flags.
        For Apple Containers, ``container list --format json`` is used and
        filters are applied in Python on the parsed output.

        Args:
            all: Include stopped containers (default: only running).
            filters: Key-value filters.  Supported keys vary by runtime.
                Common keys: ``name``, ``label``, ``status``.
        """
        if self.name == "apple":
            return self._list_apple(filters=filters, **subprocess_kwargs)
        return self._list_docker(all=all, filters=filters, **subprocess_kwargs)

    def _list_docker(
        self,
        *,
        all: bool = False,
        filters: dict[str, str] | None = None,
        **subprocess_kwargs,
    ) -> list[ContainerInfo]:
        cmd = self.build_list_command(all=all, filters=filters, format="json")
        subprocess_kwargs.setdefault("capture_output", True)
        subprocess_kwargs.setdefault("text", True)
        result = subprocess.run(cmd, **subprocess_kwargs)
        if result.returncode != 0:
            raise ContainerRuntimeError(
                f"docker ps failed: {result.stderr.strip()}"
            )
        containers = []
        for line in result.stdout.strip().splitlines():
            if line.strip():
                containers.append(ContainerInfo.from_docker_json(json.loads(line)))
        return containers

    def _list_apple(
        self,
        *,
        filters: dict[str, str] | None = None,
        **subprocess_kwargs,
    ) -> list[ContainerInfo]:
        cmd = self.build_list_command(format="json")
        subprocess_kwargs.setdefault("capture_output", True)
        subprocess_kwargs.setdefault("text", True)
        result = subprocess.run(cmd, **subprocess_kwargs)
        if result.returncode != 0:
            raise ContainerRuntimeError(
                f"container list failed: {result.stderr.strip()}"
            )
        raw = json.loads(result.stdout) if result.stdout.strip() else []
        containers = [ContainerInfo.from_apple_json(entry) for entry in raw]
        if filters:
            containers = _apply_filters(containers, filters)
        return containers

    def api(self, client: object = None) -> "DockerAPI":  # noqa: F821
        """Get a Docker daemon API client for this runtime.

        Only available when the runtime is ``"docker"`` and ``docker-py``
        is installed (``pip install containerkit[api]``).

        Args:
            client: Optional pre-configured ``docker.DockerClient`` instance.

        Raises:
            ContainerRuntimeError: If the runtime is not Docker.
            DockerAPIError: If docker-py is not installed or daemon is unreachable.
        """
        if self.name != "docker":
            raise ContainerRuntimeError(
                f"API mode is only available for the Docker runtime, not '{self.name}'."
            )
        from .api import DockerAPI

        return DockerAPI(client=client)

    # --- private helpers ---

    def _append_mounts(self, cmd: list[str], mounts: list[Mount]) -> None:
        for mount in mounts:
            if self.name == "apple":
                cmd.extend(["--mount", mount.to_apple_arg()])
            else:
                cmd.extend(["--mount", mount.to_docker_arg()])

    def _docker_host_args(self, opts: RunOptions) -> list[str]:
        if opts.network in {"host", "none"}:
            return []
        if not sys.platform.startswith("linux"):
            return []
        alias = DOCKER_HOST_ALIAS
        try:
            socket.gethostbyname(alias)
        except OSError:
            return ["--add-host", f"{alias}:host-gateway"]
        return []


def detect() -> str | None:
    """Detect which container runtime is available.

    Returns ``"apple"``, ``"docker"``, or ``None``.
    Prefers Apple Containers on macOS when both are present.
    """
    has_apple = shutil.which("container") is not None
    has_docker = shutil.which("docker") is not None

    if sys.platform == "darwin" and has_apple:
        return "apple"
    if has_docker:
        return "docker"
    if has_apple:
        return "apple"
    return None


def resolve(runtime: str | None = None) -> Runtime:
    """Resolve a runtime name to a ``Runtime`` instance.

    Args:
        runtime: ``"apple"``, ``"docker"``, ``"auto"``, or ``None`` (same as
            ``"auto"``).  When auto, the best available runtime is detected.

    Raises:
        ContainerRuntimeError: If no supported runtime is found.
    """
    name = _normalize(runtime)

    if name != "auto":
        return Runtime(name=name)

    detected = detect()
    if detected:
        return Runtime(name=detected)

    raise ContainerRuntimeError(
        "No supported container runtime found. Install Docker or Apple Containers."
    )


def _apply_filters(
    containers: list[ContainerInfo], filters: dict[str, str]
) -> list[ContainerInfo]:
    """Filter containers client-side (used for Apple Containers)."""
    result = containers
    for key, val in filters.items():
        if key == "name":
            result = [c for c in result if val in c.name]
        elif key == "status":
            result = [c for c in result if c.status == val]
        elif key == "label":
            if "=" in val:
                lk, lv = val.split("=", 1)
                result = [c for c in result if c.labels.get(lk) == lv]
            else:
                result = [c for c in result if val in c.labels]
        elif key == "id":
            result = [c for c in result if c.id.startswith(val)]
        elif key == "ancestor":
            result = [c for c in result if val in c.image]
    return result


def _normalize(value: str | None) -> str:
    if value is None:
        return "auto"
    lowered = value.strip().lower()
    if lowered in {"", "auto"}:
        return "auto"
    if lowered in {"apple", "container"}:
        return "apple"
    if lowered == "docker":
        return "docker"
    raise ContainerRuntimeError(
        f"Unsupported container runtime '{value}'. Use auto, apple, or docker."
    )
