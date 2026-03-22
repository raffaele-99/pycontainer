"""containerkit — runtime-agnostic container abstraction."""

from .models import ContainerInfo, Mount, RunOptions
from .runtime import (
    APPLE_HOST_ALIAS,
    ContainerRuntimeError,
    DOCKER_HOST_ALIAS,
    Runtime,
    detect,
    resolve,
)

__all__ = [
    "APPLE_HOST_ALIAS",
    "ContainerInfo",
    "ContainerRuntimeError",
    "DOCKER_HOST_ALIAS",
    "Mount",
    "RunOptions",
    "Runtime",
    "detect",
    "resolve",
]
