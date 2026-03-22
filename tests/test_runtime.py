from unittest.mock import patch

import pytest

import containerkit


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


def test_build_list_command_apple_ignores_options():
    rt = containerkit.resolve("apple")
    assert rt.build_list_command(all=True, filters={"label": "x"}, format="foo") == [
        "container",
        "list",
    ]
