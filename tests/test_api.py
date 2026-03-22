from unittest.mock import MagicMock, patch

import pytest

import containerkit
from containerkit.api import (
    ContainerHealth,
    ContainerState,
    ContainerStats,
    DockerAPI,
    DockerAPIError,
    _parse_stats,
)
from containerkit.models import ContainerInfo


def test_api_not_available_for_apple():
    rt = containerkit.resolve("apple")
    with pytest.raises(containerkit.ContainerRuntimeError, match="only available for the Docker"):
        rt.api()


def _make_mock_client():
    return MagicMock()


@pytest.fixture
def api():
    with patch("containerkit.api.HAS_DOCKER_PY", True):
        with patch("containerkit.api.docker", create=True):
            return DockerAPI(client=_make_mock_client())


def test_ping(api):
    api._client.ping.return_value = True
    assert api.ping() is True


def test_inspect_running(api):
    mock_ctr = MagicMock()
    mock_ctr.attrs = {
        "State": {
            "Status": "running",
            "Running": True,
            "Paused": False,
            "Pid": 1234,
            "ExitCode": 0,
            "StartedAt": "2026-01-01T00:00:00Z",
            "FinishedAt": "",
        }
    }
    api._client.containers.get.return_value = mock_ctr

    state = api.inspect("test-ctr")
    assert isinstance(state, ContainerState)
    assert state.status == "running"
    assert state.running is True
    assert state.pid == 1234
    assert state.health is None


def test_inspect_with_health(api):
    mock_ctr = MagicMock()
    mock_ctr.attrs = {
        "State": {
            "Status": "running",
            "Running": True,
            "Paused": False,
            "Pid": 42,
            "ExitCode": 0,
            "StartedAt": "",
            "FinishedAt": "",
            "Health": {
                "Status": "healthy",
                "FailingStreak": 0,
                "Log": [{"Output": "ok"}],
            },
        }
    }
    api._client.containers.get.return_value = mock_ctr

    state = api.inspect("test-ctr")
    assert state.health is not None
    assert state.health.status == "healthy"
    assert state.health.failing_streak == 0
    assert len(state.health.log) == 1


def test_health_no_healthcheck(api):
    mock_ctr = MagicMock()
    mock_ctr.attrs = {"State": {"Status": "running", "Running": True}}
    api._client.containers.get.return_value = mock_ctr

    h = api.health("test-ctr")
    assert h.status == "none"


def test_is_running(api):
    mock_ctr = MagicMock()
    mock_ctr.attrs = {"State": {"Status": "running", "Running": True}}
    api._client.containers.get.return_value = mock_ctr

    assert api.is_running("test-ctr") is True


def test_is_running_false_on_error(api):
    api._client.containers.get.side_effect = Exception("not found")
    assert api.is_running("test-ctr") is False


def test_logs(api):
    mock_ctr = MagicMock()
    mock_ctr.logs.return_value = b"hello world\n"
    api._client.containers.get.return_value = mock_ctr

    output = api.logs("test-ctr", tail=10)
    assert output == "hello world\n"
    mock_ctr.logs.assert_called_once_with(tail=10, stdout=True, stderr=True)


def test_list_containers(api):
    mock_ctr = MagicMock()
    mock_ctr.short_id = "abc123"
    mock_ctr.name = "web-1"
    mock_ctr.image.tags = ["nginx:latest"]
    mock_ctr.status = "running"
    mock_ctr.attrs = {"State": {"Status": "running"}}
    mock_ctr.labels = {"app": "web"}
    api._client.containers.list.return_value = [mock_ctr]

    result = api.list_containers(labels={"app": "web"})
    assert len(result) == 1
    assert result[0].name == "web-1"
    assert result[0].labels == {"app": "web"}
    api._client.containers.list.assert_called_once_with(
        all=True, filters={"label": ["app=web"]}
    )


def test_wait(api):
    mock_ctr = MagicMock()
    mock_ctr.wait.return_value = {"StatusCode": 0}
    api._client.containers.get.return_value = mock_ctr

    assert api.wait("test-ctr") == 0


def test_parse_stats():
    raw = {
        "cpu_stats": {
            "cpu_usage": {"total_usage": 500_000_000},
            "system_cpu_usage": 10_000_000_000,
            "online_cpus": 4,
        },
        "precpu_stats": {
            "cpu_usage": {"total_usage": 400_000_000},
            "system_cpu_usage": 9_000_000_000,
        },
        "memory_stats": {
            "usage": 104_857_600,
            "limit": 1_073_741_824,
        },
        "networks": {
            "eth0": {"rx_bytes": 1000, "tx_bytes": 2000},
        },
        "blkio_stats": {
            "io_service_bytes_recursive": [
                {"op": "read", "value": 5000},
                {"op": "write", "value": 3000},
            ],
        },
        "pids_stats": {"current": 12},
    }

    stats = _parse_stats(raw)
    assert isinstance(stats, ContainerStats)
    assert stats.cpu_percent == 40.0  # (100M / 1000M) * 4 * 100
    assert stats.memory_usage_bytes == 104_857_600
    assert stats.memory_limit_bytes == 1_073_741_824
    assert stats.network_rx_bytes == 1000
    assert stats.network_tx_bytes == 2000
    assert stats.block_read_bytes == 5000
    assert stats.block_write_bytes == 3000
    assert stats.pids == 12


def test_parse_stats_empty():
    stats = _parse_stats({})
    assert stats.cpu_percent == 0.0
    assert stats.memory_usage_bytes == 0
    assert stats.pids == 0
