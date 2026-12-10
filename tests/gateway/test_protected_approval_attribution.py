"""A timeout says nothing about intent; approval scope is never transferred."""
import pytest

from approval import gate
from approval.gateway_wait import _ApprovalEntry
from tools.file_tools_write_guards import _request_protected_instruction_approval


@pytest.mark.parametrize("decision, expected", [
    ({"resolved": False, "choice": None}, "without receiving a matching decision"),
    ({"resolved": True, "choice": "deny"}, "was denied by the user"),
    ({"resolved": False, "choice": None, "notify_failed": True}, "could not be delivered"),
])
def test_protected_gate_distinguishes_intent_from_delivery(monkeypatch, decision, expected):
    monkeypatch.setattr(gate, "_gateway_notify_cb", lambda key: lambda data: None)
    monkeypatch.setattr("approval.gateway_wait._await_gateway_decision", lambda *a, **k: decision)
    result = _request_protected_instruction_approval(["SOUL.md"])
    assert expected in result
    assert "Do NOT retry" in result
    assert "The user has NOT consented" not in result


def test_other_session_or_request_cannot_approve_local_entry():
    local = "agent:employee:local:dm:test"
    slack = "agent:employee:slack:channel:C0C1QME1SFP:1796877328.983369"
    entry = _ApprovalEntry({"command": "write", "request_id": "local-request"})
    with gate._lock:
        gate._gateway_queues[local] = [entry]
    try:
        assert gate.resolve_gateway_approval(slack, "once", request_id="local-request") == 0
        assert gate.resolve_gateway_approval(local, "once", request_id="another-request") == 0
        assert not entry.event.is_set()
        assert entry.result is None
        assert gate.resolve_gateway_approval(local, "once", request_id="local-request") == 1
        assert entry.result == "once"
    finally:
        with gate._lock:
            gate._gateway_queues.pop(local, None)
