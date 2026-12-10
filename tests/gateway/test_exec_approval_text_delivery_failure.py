"""Definitive text delivery failure is not a successfully published approval."""
from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from gateway.run_turn_runner import TurnRunner
from approval import gate
from approval.gateway_wait import _await_gateway_decision


def _turn(monkeypatch, outcome, *, scheduling_error=False):
    from gateway import run
    import gateway.run_turn_runner_approval_settle as settle
    monkeypatch.setattr(run, "_approval_send_outcome", lambda *a, **k: outcome)
    monkeypatch.setattr("gateway.run_turn_runner_approval_text.approval_text_prompt", lambda *a, **k: "approval")
    notices = Mock()
    monkeypatch.setattr(settle, "register_timeout_notice", notices)

    class Adapter:
        def pause_typing_for_chat(self, chat):
            pass

        async def send(self, *args, **kwargs):
            pass

    turn = object.__new__(TurnRunner)
    turn._ctx = SimpleNamespace(_status_adapter=Adapter(), _status_chat_id="local-chat",
                                _status_thread_metadata={"thread_id": "local-thread"}, session_key="local-session")
    turn._close_native_stream_boundary = lambda *a: None
    def schedule(coro, label):
        coro.close()
        if scheduling_error:
            raise RuntimeError("loop closed")
        future = Future()
        if outcome == "ambiguous":
            return future
        future.set_result(SimpleNamespace(success=outcome == "sent", message_id="m1", error=None))
        return future
    turn._schedule = schedule
    return turn, notices


@pytest.mark.parametrize("outcome", ["failed", "declined"])
@pytest.mark.parametrize("background", [False, True])
def test_definitive_failure_raises_in_every_lane(monkeypatch, outcome, background):
    turn, notices = _turn(monkeypatch, outcome)
    with pytest.raises(RuntimeError):
        turn._render_approval_sync({"request_id": "r1", "command": "write"}, background=background)
    notices.assert_not_called()


def test_scheduling_exception_is_not_swallowed(monkeypatch):
    turn, notices = _turn(monkeypatch, "failed", scheduling_error=True)
    with pytest.raises(RuntimeError):
        turn._render_approval_sync({"request_id": "r1", "command": "write"})
    notices.assert_not_called()


@pytest.mark.parametrize("outcome", ["sent", "ambiguous"])
def test_possible_delivery_keeps_wait_armed(monkeypatch, outcome):
    turn, notices = _turn(monkeypatch, outcome)
    turn._render_approval_sync({"request_id": "r1", "command": "write"})
    notices.assert_called_once()


def test_failed_notifier_drops_queue_without_polling(monkeypatch):
    turn, notices = _turn(monkeypatch, "failed")
    monkeypatch.setattr("approval.gateway_wait._poll_event", Mock(side_effect=AssertionError("must not wait")))
    decision = _await_gateway_decision("local-session", turn._render_approval_sync, {"command": "write"})
    assert decision == {"resolved": False, "choice": None, "notify_failed": True}
    assert not gate._gateway_queues.get("local-session")
    notices.assert_not_called()
