import json
from unittest.mock import patch

import pytest

import containerkit
from containerkit.models import ContainerInfo
from containerkit.runtime import _apply_filters


def test_detect_returns_none_when_nothing_available():
    with patch("shutil.which", return_value=None):
        assert containerkit.detect() is None


def test_detect_finds_docker():
    def which(name):
        return "/usr/bin/docker" if name == "docker" else None

    with patch("shutil.which", side_effect=which):
        assert containerkit.detect() == "docker"


def test_resolve_explicit_docker():
    rt = containerkit.resolve("docker")
    assert rt.name == "docker"
    assert rt.binary == "docker"


def test_resolve_explicit_apple():
    rt = containerkit.resolve("apple")
    assert rt.name == "apple"
    assert rt.binary == "container"


def test_resolve_auto_raises_when_nothing():
    with patch("containerkit.runtime.detect", return_value=None):
        with pytest.raises(containerkit.ContainerRuntimeError):
            containerkit.resolve("auto")


def test_resolve_invalid_runtime():
    with pytest.raises(containerkit.ContainerRuntimeError):
        containerkit.resolve("podman")


def test_host_alias():
    assert containerkit.resolve("docker").host_alias == containerkit.DOCKER_HOST_ALIAS
    assert containerkit.resolve("apple").host_alias == containerkit.APPLE_HOST_ALIAS


def test_resolve_host_alias_cross_runtime():
    rt = containerkit.resolve("docker")
    assert rt.resolve_host_alias(containerkit.APPLE_HOST_ALIAS) == containerkit.DOCKER_HOST_ALIAS


def test_mount_to_apple_arg():
    m = containerkit.Mount("/host/path", "/container/path", readonly=True)
    assert m.to_apple_arg() == "source=/host/path,target=/container/path,readonly"


def test_mount_to_docker_arg():
    m = containerkit.Mount("/host/path", "/container/path")
    assert m.to_docker_arg() == "type=bind,source=/host/path,target=/container/path"


def test_build_run_command_docker():
    rt = containerkit.resolve("docker")
    opts = containerkit.RunOptions(
        name="test",
        mounts=[containerkit.Mount("/a", "/b")],
        env={"FOO": "bar"},
    )
    cmd = rt.build_run_command("ubuntu:latest", ["echo", "hi"], opts)
    assert cmd[0] == "docker"
    assert "run" in cmd
    assert "--name" in cmd
    assert "test" in cmd
    assert "-e" in cmd
    assert "FOO=bar" in cmd
    assert "ubuntu:latest" in cmd
    assert cmd[-2:] == ["echo", "hi"]


def test_build_run_command_apple():
    rt = containerkit.resolve("apple")
    cmd = rt.build_run_command("myimage:latest", ["sh"])
    assert cmd[0] == "container"
    assert cmd[1] == "run"
    assert "myimage:latest" in cmd
    assert cmd[-1] == "sh"


def test_build_run_command_minimal():
    rt = containerkit.resolve("docker")
    cmd = rt.build_run_command("alpine")
    assert cmd == ["docker", "run", "--rm", "alpine"]


def test_build_exec_command():
    rt = containerkit.resolve("docker")
    cmd = rt.build_exec_command("mycontainer", ["bash"], interactive=True, tty=True)
    assert cmd == ["docker", "exec", "-i", "-t", "mycontainer", "bash"]


def test_build_build_command():
    rt = containerkit.resolve("apple")
    cmd = rt.build_build_command("myapp:v1", ".", file="Dockerfile.dev")
    assert cmd == ["container", "build", "-t", "myapp:v1", "-f", "Dockerfile.dev", "."]


def test_build_pull_command():
    rt = containerkit.resolve("docker")
    assert rt.build_pull_command("nginx") == ["docker", "pull", "nginx"]


def test_build_stop_command():
    rt = containerkit.resolve("apple")
    assert rt.build_stop_command("ctr1") == ["container", "stop", "ctr1"]


def test_build_rm_command_force():
    rt = containerkit.resolve("docker")
    assert rt.build_rm_command("ctr1", force=True) == ["docker", "rm", "-f", "ctr1"]


def test_build_list_command_docker_default():
    rt = containerkit.resolve("docker")
    assert rt.build_list_command() == ["docker", "ps"]


def test_build_list_command_docker_all():
    rt = containerkit.resolve("docker")
    assert rt.build_list_command(all=True) == ["docker", "ps", "-a"]


def test_build_list_command_docker_filters():
    rt = containerkit.resolve("docker")
    cmd = rt.build_list_command(filters={"label": "app=web", "status": "running"})
    assert cmd[0:2] == ["docker", "ps"]
    assert "--filter" in cmd
    assert "label=app=web" in cmd
    assert "status=running" in cmd


def test_build_list_command_docker_format():
    rt = containerkit.resolve("docker")
    cmd = rt.build_list_command(format="{{.Names}}")
    assert cmd == ["docker", "ps", "--format", "{{.Names}}"]


def test_build_list_command_apple():
    rt = containerkit.resolve("apple")
    assert rt.build_list_command() == ["container", "list"]


def test_build_list_command_apple_format():
    rt = containerkit.resolve("apple")
    assert rt.build_list_command(format="json") == ["container", "list", "--format", "json"]


def test_build_list_command_apple_no_filter_flags():
    rt = containerkit.resolve("apple")
    cmd = rt.build_list_command(all=True, filters={"label": "x"})
    assert cmd == ["container", "list"]


# --- ContainerInfo parsing ---


def test_container_info_from_apple_json():
    data = {
        "status": "running",
        "configuration": {
            "id": "my-ctr",
            "image": {"reference": "nginx:latest"},
            "labels": {"app": "web"},
        },
    }
    info = ContainerInfo.from_apple_json(data)
    assert info.id == "my-ctr"
    assert info.name == "my-ctr"
    assert info.image == "nginx:latest"
    assert info.status == "running"
    assert info.labels == {"app": "web"}


def test_container_info_from_docker_json():
    data = {
        "ID": "abc123def",
        "Names": "web-1",
        "Image": "nginx:latest",
        "Status": "Up 2 hours",
        "State": "running",
        "Labels": "app=web,env=prod",
    }
    info = ContainerInfo.from_docker_json(data)
    assert info.id == "abc123def"
    assert info.name == "web-1"
    assert info.image == "nginx:latest"
    assert info.state == "running"
    assert info.labels == {"app": "web", "env": "prod"}


# --- _apply_filters ---


_SAMPLE_CONTAINERS = [
    ContainerInfo(id="abc123", name="web-1", image="nginx:latest", status="running", state="running", labels={"app": "web"}),
    ContainerInfo(id="def456", name="db-1", image="postgres:16", status="running", state="running", labels={"app": "db"}),
    ContainerInfo(id="ghi789", name="worker-1", image="myapp:latest", status="exited", state="exited", labels={"app": "web", "role": "worker"}),
]


def test_apply_filters_by_name():
    result = _apply_filters(_SAMPLE_CONTAINERS, {"name": "web"})
    assert len(result) == 1
    assert result[0].name == "web-1"


def test_apply_filters_by_status():
    result = _apply_filters(_SAMPLE_CONTAINERS, {"status": "exited"})
    assert len(result) == 1
    assert result[0].name == "worker-1"


def test_apply_filters_by_label_kv():
    result = _apply_filters(_SAMPLE_CONTAINERS, {"label": "app=web"})
    assert len(result) == 2
    assert {c.name for c in result} == {"web-1", "worker-1"}


def test_apply_filters_by_label_key_only():
    result = _apply_filters(_SAMPLE_CONTAINERS, {"label": "role"})
    assert len(result) == 1
    assert result[0].name == "worker-1"


def test_apply_filters_by_id_prefix():
    result = _apply_filters(_SAMPLE_CONTAINERS, {"id": "def"})
    assert len(result) == 1
    assert result[0].name == "db-1"


def test_apply_filters_by_ancestor():
    result = _apply_filters(_SAMPLE_CONTAINERS, {"ancestor": "nginx"})
    assert len(result) == 1
    assert result[0].name == "web-1"


# --- Runtime.list() ---


def test_list_apple(tmp_path):
    apple_json = json.dumps([
        {
            "status": "running",
            "configuration": {
                "id": "web-1",
                "image": {"reference": "nginx:latest"},
                "labels": {"app": "web"},
            },
        },
        {
            "status": "running",
            "configuration": {
                "id": "db-1",
                "image": {"reference": "postgres:16"},
                "labels": {"app": "db"},
            },
        },
    ])
    # Write a fake "container" script
    script = tmp_path / "container"
    script.write_text(f'#!/bin/sh\necho \'{apple_json}\'\n')
    script.chmod(0o755)

    rt = containerkit.resolve("apple")
    with patch.object(rt, "build_list_command", return_value=[str(script), "list", "--format", "json"]):
        result = rt.list()
    assert len(result) == 2
    assert result[0].name == "web-1"
    assert result[1].image == "postgres:16"


def test_list_apple_with_filters(tmp_path):
    apple_json = json.dumps([
        {
            "status": "running",
            "configuration": {
                "id": "web-1",
                "image": {"reference": "nginx:latest"},
                "labels": {"app": "web"},
            },
        },
        {
            "status": "running",
            "configuration": {
                "id": "db-1",
                "image": {"reference": "postgres:16"},
                "labels": {"app": "db"},
            },
        },
    ])
    script = tmp_path / "container"
    script.write_text(f'#!/bin/sh\necho \'{apple_json}\'\n')
    script.chmod(0o755)

    rt = containerkit.resolve("apple")
    with patch.object(rt, "build_list_command", return_value=[str(script), "list", "--format", "json"]):
        result = rt.list(filters={"label": "app=db"})
    assert len(result) == 1
    assert result[0].name == "db-1"


def test_list_docker(tmp_path):
    # Docker outputs one JSON object per line
    lines = [
        json.dumps({"ID": "abc123", "Names": "web-1", "Image": "nginx", "Status": "Up", "State": "running", "Labels": "app=web"}),
        json.dumps({"ID": "def456", "Names": "db-1", "Image": "postgres", "Status": "Up", "State": "running", "Labels": ""}),
    ]
    script = tmp_path / "docker"
    script.write_text(f'#!/bin/sh\necho \'{lines[0]}\'\necho \'{lines[1]}\'\n')
    script.chmod(0o755)

    rt = containerkit.resolve("docker")
    with patch.object(rt, "build_list_command", return_value=[str(script)]):
        result = rt.list()
    assert len(result) == 2
    assert result[0].name == "web-1"
    assert result[1].labels == {}
