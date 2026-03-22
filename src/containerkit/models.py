from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Mount:
    """A bind mount from host to container."""

    source: str
    target: str
    readonly: bool = False

    def to_apple_arg(self) -> str:
        parts = [f"source={self.source}", f"target={self.target}"]
        if self.readonly:
            parts.append("readonly")
        return ",".join(parts)

    def to_docker_arg(self) -> str:
        parts = ["type=bind", f"source={self.source}", f"target={self.target}"]
        if self.readonly:
            parts.append("readonly")
        return ",".join(parts)


@dataclass
class RunOptions:
    """Options for a container run command."""

    name: str | None = None
    remove: bool = True
    interactive: bool = False
    tty: bool = False
    env: dict[str, str] = field(default_factory=dict)
    env_file: str | None = None
    mounts: list[Mount] = field(default_factory=list)
    network: str | None = None
    workdir: str | None = None
    cpus: str | None = None
    memory: str | None = None
    extra_args: list[str] = field(default_factory=list)
