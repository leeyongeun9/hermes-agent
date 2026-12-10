"""Process-local opaque replay capabilities. Never part of messages or wire objects.

Providers register only after a successful completion (including a clean stream
EOF). A capability must bind the original account/runtime and reject unavailable
bindings without routing, retrying, or lifting max_output_tokens. The owning
client alone may interpret it. Unsupported/non-weakref objects fail closed.
"""
import threading
import weakref
from types import SimpleNamespace


class ReplayableResponse(SimpleNamespace):
    """Host response namespace supporting weak sidecars without wire fields."""

_lock = threading.RLock()
_bindings = {}


def bind_prompt_cache_replay(response, owner, binding):
    key = id(response)
    def discard(ref):
        with _lock:
            if _bindings.get(key, (None,))[0] is ref:
                _bindings.pop(key, None)
    try:
        ref = weakref.ref(response, discard)
    except TypeError:
        return False
    with _lock:
        _bindings[key] = (ref, owner, binding)
    return True


def prompt_cache_replay_binding(response, owner):
    with _lock:
        item = _bindings.get(id(response))
        return item[2] if item and item[0]() is response and item[1] is owner else None


def prompt_cache_replay_owner(response):
    with _lock:
        item = _bindings.get(id(response))
        return item[1] if item and item[0]() is response else None


def transfer_prompt_cache_replay(source, response):
    with _lock:
        item = _bindings.get(id(source))
        if item and item[0]() is source:
            bind_prompt_cache_replay(response, item[1], item[2])
