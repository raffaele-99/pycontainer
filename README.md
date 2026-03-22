# containerkit

Runtime-agnostic container abstraction for Python. Write code once, run it on Docker or Apple Containers.

## Install

```bash
pip install containerkit

# With optional Docker daemon API support
pip install containerkit[api]
```

## Quick start

```python
import containerkit

# Auto-detect the best available runtime (Apple Containers on macOS, Docker elsewhere)
rt = containerkit.resolve()

# Or pick one explicitly
rt = containerkit.resolve("docker")
rt = containerkit.resolve("apple")
```

## CLI mode (Docker + Apple Containers)

Build and execute container commands portably across runtimes. No extra dependencies required.

### Run a container

```python
rt = containerkit.resolve()

# Minimal — returns subprocess.CompletedProcess
result = rt.run("alpine", ["echo", "hello"], capture_output=True, text=True)
print(result.stdout)

# With options
opts = containerkit.RunOptions(
    name="my-app",
    mounts=[containerkit.Mount("/host/data", "/data", readonly=True)],
    env={"DATABASE_URL": "postgres://..."},
    network="bridge",
    cpus="2",
    memory="512m",
    workdir="/app",
)
rt.run("myimage:latest", ["python", "main.py"], opts)
```

### Build command lists (for subprocess, logging, etc.)

```python
cmd = rt.build_run_command("ubuntu:latest", ["bash"])
# Docker:  ["docker", "run", "--rm", "ubuntu:latest", "bash"]
# Apple:   ["container", "run", "--rm", "ubuntu:latest", "bash"]

cmd = rt.build_exec_command("my-ctr", ["bash"], interactive=True, tty=True)
cmd = rt.build_build_command("myapp:v1", ".", file="Dockerfile.dev")
cmd = rt.build_pull_command("nginx:latest")
cmd = rt.build_stop_command("my-ctr")
cmd = rt.build_rm_command("my-ctr", force=True)
```

### Mounts

Mount syntax differs between runtimes. `containerkit.Mount` handles the translation:

```python
m = containerkit.Mount("/host/path", "/container/path", readonly=True)

m.to_docker_arg()  # "type=bind,source=/host/path,target=/container/path,readonly"
m.to_apple_arg()   # "source=/host/path,target=/container/path,readonly"
```

### Host aliases

Containers reach the host via different hostnames depending on the runtime. `containerkit` handles this automatically and can convert between them:

```python
rt = containerkit.resolve("docker")
rt.host_alias  # "host.docker.internal"

# Auto-converts if you switch runtimes
rt.resolve_host_alias("host.container.internal")  # -> "host.docker.internal"
```

## API mode (Docker only)

For operations that benefit from the Docker daemon API — health checks, stats, inspection, logs — install the `api` extra and use `rt.api()`:

```bash
pip install containerkit[api]
```

```python
rt = containerkit.resolve("docker")
api = rt.api()
```

### Health checks

```python
health = api.health("my-container")
print(health.status)           # "healthy", "unhealthy", "starting", or "none"
print(health.failing_streak)   # 0

alive = api.is_running("my-container")  # True / False
```

### Container inspection

```python
state = api.inspect("my-container")
print(state.status)       # "running"
print(state.running)      # True
print(state.pid)          # 12345
print(state.exit_code)    # 0
print(state.started_at)   # "2026-01-01T00:00:00Z"

# Health info is included when available
if state.health:
    print(state.health.status)
```

### Resource stats

```python
stats = api.stats("my-container")
print(f"CPU: {stats.cpu_percent}%")
print(f"Memory: {stats.memory_usage_bytes / 1024**2:.0f} MB")
print(f"Network RX: {stats.network_rx_bytes}")
print(f"PIDs: {stats.pids}")
```

### Container listing

```python
# List all containers
containers = api.list_containers()

# Filter by labels
managed = api.list_containers(labels={"app": "web", "env": "prod"})
for c in managed:
    print(f"{c.name}: {c.status} ({c.image})")
```

### Logs

```python
output = api.logs("my-container", tail=100)
print(output)
```

### Wait for exit

```python
exit_code = api.wait("my-container", timeout=30)
```

### Daemon connectivity

```python
api.ping()  # True or raises DockerAPIError
```

## Runtime detection

```python
# Returns "apple", "docker", or None
detected = containerkit.detect()

# On macOS with both installed: prefers Apple Containers
# On Linux: uses Docker
# Neither found: returns None
```

## Error handling

```python
from containerkit import ContainerRuntimeError
from containerkit.api import DockerAPIError

try:
    rt = containerkit.resolve()
except ContainerRuntimeError:
    print("No container runtime available")

try:
    api = rt.api()
    api.health("missing-container")
except DockerAPIError as e:
    print(f"API error: {e}")
```

## API reference

### Top-level

| Function | Description |
|----------|-------------|
| `resolve(runtime=None)` | Resolve a runtime name to a `Runtime` instance |
| `detect()` | Detect which runtime is available |

### `Runtime`

| Method | Description |
|--------|-------------|
| `build_run_command(image, command, options)` | Build a `run` command list |
| `run(image, command, options, **kwargs)` | Build and execute via `subprocess.run` |
| `build_exec_command(container, command, ...)` | Build an `exec` command list |
| `build_build_command(tag, context, ...)` | Build a `build` command list |
| `build_pull_command(image)` | Build a `pull` command list |
| `build_stop_command(container)` | Build a `stop` command list |
| `build_rm_command(container, force=False)` | Build an `rm` command list |
| `api(client=None)` | Get a `DockerAPI` instance (Docker only) |

### `DockerAPI`

| Method | Description |
|--------|-------------|
| `ping()` | Check daemon connectivity |
| `inspect(container)` | Get container state |
| `health(container)` | Get health check status |
| `is_running(container)` | Check if container is running |
| `stats(container)` | Get resource usage snapshot |
| `logs(container, ...)` | Get container logs |
| `list_containers(...)` | List containers with optional label filters |
| `wait(container, timeout=None)` | Wait for container to exit |
| `close()` | Close the API connection |


