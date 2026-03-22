"""Optional Docker daemon API client using docker-py.

This module is only usable when ``docker`` (docker-py) is installed::

    pip install containerkit[api]

Usage::

    from containerkit import resolve
    rt = resolve("docker")
    api = rt.api()  # raises if docker-py not installed or runtime is apple

    info = api.inspect("my-container")
    stats = api.stats("my-container")
    health = api.health("my-container")
    containers = api.list_containers(labels={"app": "web"})
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .runtime import ContainerRuntimeError

try:
    import docker
    from docker import DockerClient
    from docker.errors import DockerException

    HAS_DOCKER_PY = True
except ImportError:
    HAS_DOCKER_PY = False
    DockerClient = None  # type: ignore[assignment,misc]
    DockerException = Exception  # type: ignore[assignment,misc]


class DockerAPIError(ContainerRuntimeError):
    """Raised when a Docker API call fails."""


@dataclass
class ContainerHealth:
    """Parsed health check result for a container."""

    status: str  # "healthy", "unhealthy", "starting", "none"
    failing_streak: int = 0
    log: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ContainerState:
    """Parsed container state from inspection."""

    status: str  # "created", "running", "paused", "restarting", "removing", "exited", "dead"
    running: bool = False
    paused: bool = False
    pid: int = 0
    exit_code: int = 0
    started_at: str = ""
    finished_at: str = ""
    health: ContainerHealth | None = None


@dataclass
class ContainerInfo:
    """Summary of a container from listing."""

    id: str
    name: str
    image: str
    status: str
    state: str
    labels: dict[str, str] = field(default_factory=dict)


@dataclass
class ContainerStats:
    """Parsed resource usage stats."""

    cpu_percent: float = 0.0
    memory_usage_bytes: int = 0
    memory_limit_bytes: int = 0
    memory_percent: float = 0.0
    network_rx_bytes: int = 0
    network_tx_bytes: int = 0
    block_read_bytes: int = 0
    block_write_bytes: int = 0
    pids: int = 0


class DockerAPI:
    """Docker daemon API client wrapping docker-py.

    Do not instantiate directly — use ``Runtime.api()`` instead.
    """

    def __init__(self, client: Any = None) -> None:
        if not HAS_DOCKER_PY:
            raise DockerAPIError(
                "docker-py is not installed. Install it with: pip install containerkit[api]"
            )
        try:
            self._client: Any = client or docker.from_env()
        except DockerException as exc:
            raise DockerAPIError(f"Failed to connect to Docker daemon: {exc}") from exc

    def ping(self) -> bool:
        """Check if the Docker daemon is reachable."""
        try:
            return self._client.ping()
        except DockerException as exc:
            raise DockerAPIError(f"Docker daemon unreachable: {exc}") from exc

    def inspect(self, container: str) -> ContainerState:
        """Inspect a container and return its state."""
        try:
            ctr = self._client.containers.get(container)
            attrs = ctr.attrs
        except DockerException as exc:
            raise DockerAPIError(f"Failed to inspect container '{container}': {exc}") from exc

        state = attrs.get("State", {})
        health_data = state.get("Health")
        health = None
        if health_data:
            health = ContainerHealth(
                status=health_data.get("Status", "none"),
                failing_streak=health_data.get("FailingStreak", 0),
                log=health_data.get("Log", []),
            )

        return ContainerState(
            status=state.get("Status", "unknown"),
            running=state.get("Running", False),
            paused=state.get("Paused", False),
            pid=state.get("Pid", 0),
            exit_code=state.get("ExitCode", 0),
            started_at=state.get("StartedAt", ""),
            finished_at=state.get("FinishedAt", ""),
            health=health,
        )

    def health(self, container: str) -> ContainerHealth:
        """Get the health check status of a container.

        Returns a health object with status ``"none"`` if the container
        has no health check configured.
        """
        state = self.inspect(container)
        if state.health:
            return state.health
        return ContainerHealth(status="none")

    def is_running(self, container: str) -> bool:
        """Check if a container is currently running."""
        try:
            return self.inspect(container).running
        except DockerAPIError:
            return False

    def stats(self, container: str) -> ContainerStats:
        """Get a single snapshot of container resource usage."""
        try:
            ctr = self._client.containers.get(container)
            raw = ctr.stats(stream=False)
        except DockerException as exc:
            raise DockerAPIError(f"Failed to get stats for '{container}': {exc}") from exc

        return _parse_stats(raw)

    def logs(
        self,
        container: str,
        *,
        tail: int | str = "all",
        since: int | None = None,
        stdout: bool = True,
        stderr: bool = True,
    ) -> str:
        """Get container logs as a string."""
        try:
            ctr = self._client.containers.get(container)
            kwargs: dict[str, Any] = {
                "tail": tail,
                "stdout": stdout,
                "stderr": stderr,
            }
            if since is not None:
                kwargs["since"] = since
            output = ctr.logs(**kwargs)
        except DockerException as exc:
            raise DockerAPIError(f"Failed to get logs for '{container}': {exc}") from exc

        if isinstance(output, bytes):
            return output.decode("utf-8", errors="replace")
        return output

    def list_containers(
        self,
        *,
        all: bool = True,
        labels: dict[str, str] | None = None,
        filters: dict[str, Any] | None = None,
    ) -> list[ContainerInfo]:
        """List containers, optionally filtered by labels."""
        try:
            f = dict(filters) if filters else {}
            if labels:
                f["label"] = [f"{k}={v}" for k, v in labels.items()]
            containers = self._client.containers.list(all=all, filters=f)
        except DockerException as exc:
            raise DockerAPIError(f"Failed to list containers: {exc}") from exc

        result = []
        for ctr in containers:
            result.append(
                ContainerInfo(
                    id=ctr.short_id,
                    name=ctr.name,
                    image=",".join(ctr.image.tags) if ctr.image.tags else ctr.image.short_id,
                    status=ctr.status,
                    state=ctr.attrs.get("State", {}).get("Status", "unknown"),
                    labels=ctr.labels or {},
                )
            )
        return result

    def wait(self, container: str, *, timeout: int | None = None) -> int:
        """Wait for a container to exit and return the exit code."""
        try:
            ctr = self._client.containers.get(container)
            kwargs: dict[str, Any] = {}
            if timeout is not None:
                kwargs["timeout"] = timeout
            result = ctr.wait(**kwargs)
        except DockerException as exc:
            raise DockerAPIError(f"Failed to wait on '{container}': {exc}") from exc

        return result.get("StatusCode", -1)

    def close(self) -> None:
        """Close the underlying Docker client connection."""
        try:
            self._client.close()
        except Exception:
            pass


def _parse_stats(raw: dict) -> ContainerStats:
    """Parse raw Docker stats JSON into a ContainerStats object."""
    cpu = raw.get("cpu_stats", {})
    precpu = raw.get("precpu_stats", {})
    memory = raw.get("memory_stats", {})
    networks = raw.get("networks", {})
    blkio = raw.get("blkio_stats", {})
    pids = raw.get("pids_stats", {})

    # CPU percentage
    cpu_delta = cpu.get("cpu_usage", {}).get("total_usage", 0) - precpu.get(
        "cpu_usage", {}
    ).get("total_usage", 0)
    system_delta = cpu.get("system_cpu_usage", 0) - precpu.get("system_cpu_usage", 0)
    num_cpus = cpu.get("online_cpus", 1)
    cpu_percent = 0.0
    if system_delta > 0 and cpu_delta > 0:
        cpu_percent = (cpu_delta / system_delta) * num_cpus * 100.0

    # Memory
    mem_usage = memory.get("usage", 0)
    mem_limit = memory.get("limit", 0)
    mem_percent = (mem_usage / mem_limit * 100.0) if mem_limit > 0 else 0.0

    # Network
    rx_bytes = sum(v.get("rx_bytes", 0) for v in networks.values())
    tx_bytes = sum(v.get("tx_bytes", 0) for v in networks.values())

    # Block I/O
    read_bytes = 0
    write_bytes = 0
    for entry in blkio.get("io_service_bytes_recursive", []) or []:
        op = entry.get("op", "").lower()
        if op == "read":
            read_bytes += entry.get("value", 0)
        elif op == "write":
            write_bytes += entry.get("value", 0)

    return ContainerStats(
        cpu_percent=round(cpu_percent, 2),
        memory_usage_bytes=mem_usage,
        memory_limit_bytes=mem_limit,
        memory_percent=round(mem_percent, 2),
        network_rx_bytes=rx_bytes,
        network_tx_bytes=tx_bytes,
        block_read_bytes=read_bytes,
        block_write_bytes=write_bytes,
        pids=pids.get("current", 0),
    )
