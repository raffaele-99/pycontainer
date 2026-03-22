from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ContainerInfo:
    """Summary of a container from listing."""

    id: str
    name: str
    image: str
    status: str
    state: str
    labels: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_apple_json(cls, data: dict[str, Any]) -> ContainerInfo:
        """Parse a container entry from ``container list --format json``."""
        config = data.get("configuration", {})
        image_ref = config.get("image", {}).get("reference", "")
        return cls(
            id=config.get("id", ""),
            name=config.get("id", ""),
            image=image_ref,
            status=data.get("status", "unknown"),
            state=data.get("status", "unknown"),
            labels=config.get("labels", {}),
        )

    @classmethod
    def from_docker_json(cls, data: dict[str, Any]) -> ContainerInfo:
        """Parse a container entry from ``docker ps --format json``."""
        label_str = data.get("Labels", "")
        labels: dict[str, str] = {}
        if label_str:
            for part in label_str.split(","):
                if "=" in part:
                    k, v = part.split("=", 1)
                    labels[k] = v
        return cls(
            id=data.get("ID", ""),
            name=data.get("Names", ""),
            image=data.get("Image", ""),
            status=data.get("Status", ""),
            state=data.get("State", "unknown"),
            labels=labels,
        )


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
