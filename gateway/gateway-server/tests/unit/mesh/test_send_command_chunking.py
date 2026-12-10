# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for chunked remote-CLI response reassembly in MeshService.send_command.

Covers the `cmd` + `cmore` pull loop: the firmware returns a
``[seq, more, text]`` envelope and the gateway drains follow-up chunks until
``more`` is false, then joins them. Also covers a bare-string reply, which is
refused, and the loop safety cap.
"""

from types import SimpleNamespace
from typing import Any

import pytest

from src.mesh.coap_rpc import WISUN_TIMING
from src.mesh.mesh_sweep import DEFAULT_MESH_ID
from src.mesh.service import (
    _CLI_MAX_RESPONSE_CHUNKS,
    _CLI_PENDING_MAX_SEC,
    _CLI_PENDING_POLL_SEC,
    MeshService,
    _parse_cli_chunk,
)


class _FakeNode:
    online = True
    uri = "coap://[::1]"
    mesh_id = DEFAULT_MESH_ID


class _ScriptedRPC:
    """Returns queued responses per verb and records every call."""

    def __init__(self, *, cmd: Any, cmore: list[Any] | None = None) -> None:
        self._cmd = cmd
        self._cmore = list(cmore or [])
        self.calls: list[tuple[str, list[Any]]] = []

    def attempt_timeout(self, uri: str, configured: float, verb: str, **_kw: Any) -> float:
        return configured

    async def send_rpc_with_timeout(self, uri: str, verb: str, args: list[Any], timeout: float, **_kw: Any) -> Any:
        self.calls.append((verb, args))
        if verb == "cmd":
            return self._cmd
        if verb == "cmore":
            return self._cmore.pop(0) if self._cmore else [args[0], False, ""]
        raise AssertionError(f"unexpected verb {verb!r}")


def _service(rpc: _ScriptedRPC) -> MeshService:
    svc = MeshService(rpc=rpc)
    svc._gateway = SimpleNamespace(sweeps={DEFAULT_MESH_ID: SimpleNamespace(timing=WISUN_TIMING)})  # type: ignore[assignment]
    svc.get_node = lambda _device_id: _FakeNode()  # type: ignore[method-assign]
    return svc


@pytest.mark.unit
def test_parse_cli_chunk_valid():
    assert _parse_cli_chunk([3, True, "hi"]) == (3, True, "hi")


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad",
    ["a bare string", None, [1, True], [1, True, "x", "extra"], ["seq", True, "x"], [1, "more", "x"], [1, True, 5]],
)
def test_parse_cli_chunk_rejects_bad_shapes(bad: Any):
    assert _parse_cli_chunk(bad) is None


@pytest.mark.unit
async def test_reassembles_multi_chunk():
    rpc = _ScriptedRPC(cmd=[1, True, "AAA"], cmore=[[1, True, "BBB"], [1, False, "CCC"]])
    result = await _service(rpc).send_command("dev", "help")
    assert result == "AAABBBCCC"
    assert rpc.calls == [("cmd", ["help"]), ("cmore", [1]), ("cmore", [1])]


@pytest.mark.unit
async def test_single_chunk_no_cmore():
    rpc = _ScriptedRPC(cmd=[1, False, "hello"])
    result = await _service(rpc).send_command("dev", "version")
    assert result == "hello"
    assert rpc.calls == [("cmd", ["version"])]


@pytest.mark.unit
async def test_a_bare_string_reply_is_refused(caplog: pytest.LogCaptureFixture):
    rpc = _ScriptedRPC(cmd="unchunked output")
    with caplog.at_level("WARNING"):
        result = await _service(rpc).send_command("dev", "version")
    assert result == ""
    assert rpc.calls == [("cmd", ["version"])]  # no cmore follow-up
    assert any("Unexpected cmd response shape" in r.message for r in caplog.records)


@pytest.mark.unit
async def test_empty_response():
    rpc = _ScriptedRPC(cmd=[1, False, ""])
    assert await _service(rpc).send_command("dev", "noop") == ""


@pytest.mark.unit
async def test_none_response():
    rpc = _ScriptedRPC(cmd=None)
    assert await _service(rpc).send_command("dev", "noop") == ""


@pytest.mark.unit
async def test_malformed_continuation_stops():
    rpc = _ScriptedRPC(cmd=[1, True, "A"], cmore=["garbage"])
    result = await _service(rpc).send_command("dev", "help")
    assert result == "A"
    assert rpc.calls == [("cmd", ["help"]), ("cmore", [1])]


@pytest.mark.unit
async def test_loop_cap_truncates_runaway_node(caplog: pytest.LogCaptureFixture):
    # A node that always says "more" must not spin the loop forever.
    rpc = _ScriptedRPC(cmd=[1, True, "x"], cmore=[[1, True, "x"]] * 1000)
    with caplog.at_level("WARNING"):
        result = await _service(rpc).send_command("dev", "flood")
    assert len(result) == _CLI_MAX_RESPONSE_CHUNKS  # one char per chunk
    cmore_calls = sum(1 for verb, _ in rpc.calls if verb == "cmore")
    assert cmore_calls == _CLI_MAX_RESPONSE_CHUNKS - 1  # cmd contributed the first chunk
    assert any("exceeded" in r.message for r in caplog.records)


# --- deferred answers: an empty chunk with `more` set is "ask again"


@pytest.fixture
def no_wait(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Pending polls do not sleep; returns the sleeps asked for."""
    slept: list[float] = []

    async def _sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr("src.mesh.service.sleep", _sleep)
    return slept


@pytest.mark.unit
async def test_pending_then_answer(no_wait: list[float]):
    rpc = _ScriptedRPC(cmd=[4, True, ""], cmore=[[4, True, ""], [4, True, ""], [4, False, "Done"]])
    result = await _service(rpc).send_command("dev", "ot state")
    assert result == "Done"
    assert rpc.calls == [("cmd", ["ot state"])] + [("cmore", [4])] * 3
    assert no_wait == [_CLI_PENDING_POLL_SEC] * 3


@pytest.mark.unit
async def test_pending_answer_pages(no_wait: list[float]):
    rpc = _ScriptedRPC(cmd=[2, True, ""], cmore=[[2, True, "AAA"], [2, False, "BBB"]])
    assert await _service(rpc).send_command("dev", "ot neighbor table") == "AAABBB"
    assert no_wait == [_CLI_PENDING_POLL_SEC]  # only before the first pull


@pytest.mark.unit
async def test_pending_does_not_count_against_cap(no_wait: list[float]):
    pending = [[1, True, ""]] * (_CLI_MAX_RESPONSE_CHUNKS + 5)
    rpc = _ScriptedRPC(cmd=[1, True, ""], cmore=[*pending, [1, False, "late"]])
    assert await _service(rpc).send_command("dev", "env") == "late"


@pytest.mark.unit
async def test_pending_forever_times_out(monkeypatch: pytest.MonkeyPatch, no_wait: list[float]):
    from src.core.devices.exceptions import MeshCommandTimeoutError

    t = [0.0]

    def _monotonic() -> float:
        t[0] += 1.0
        return t[0]

    monkeypatch.setattr("src.mesh.service.monotonic", _monotonic)
    rpc = _ScriptedRPC(cmd=[1, True, ""], cmore=[[1, True, ""]] * 1000)
    with pytest.raises(MeshCommandTimeoutError):
        await _service(rpc).send_command("dev", "ot scan")
    assert len(no_wait) <= _CLI_PENDING_MAX_SEC + 1
