"""Pure synthetic regression: independent Slack roots are not recursive replies.

Exercise the actual authorization methods without constructing a live gateway.
No network, profile settings, restart or operational messages.
"""
import ast
from pathlib import Path
from types import SimpleNamespace
from gateway.bot_loop_guard import BotLoopGuard, BotLoopGuardSettings


def methods():
    tree = ast.parse((Path(__file__).parents[2] / 'gateway/authz_mixin.py').read_text())
    names = {'_bot_loop_guard_conversation', '_bot_loop_guard_chain_conversation'}
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in names]
    ns = {'SessionSource': object}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<authorization-keys>', 'exec'), ns)
    class Keys:
        def _adapter_profile_for_source(self, source):
            return 'employee'
    for name in names:
        if name in ns:
            setattr(Keys, name, ns[name])
    return Keys(), tree


def source(root=None, message='new-root', platform='slack'):
    return SimpleNamespace(platform=SimpleNamespace(value=platform), chat_id='C1',
                           thread_id=root, message_id=message)


def chain_key(keys, src):
    # Baseline fallback reproduces the old channel-wide behavior.
    return getattr(keys, '_bot_loop_guard_chain_conversation', keys._bot_loop_guard_conversation)(src)


def test_new_root_passes_same_root_recursive_reply_blocked():
    keys, _ = methods()
    guard = BotLoopGuard(settings=lambda: BotLoopGuardSettings())
    a = source('1796619316.855899')
    b = source('1796619394.542629')
    assert guard.chain_admit(chain_key(keys, a), 'INTAKEAI', 'ask', is_bot=True)[0]
    guard.note_reply(chain_key(keys, a), 'INTAKEAI')
    assert guard.chain_admit(chain_key(keys, b), 'INTAKEAI', 'all centers', is_bot=True)[0]
    assert guard.chain_admit(chain_key(keys, a), 'INTAKEAI', 'recursive reply', is_bot=True) == (False, 'reply_to_reply')


def test_top_level_own_timestamp_and_replies_share_root():
    keys, _ = methods()
    assert chain_key(keys, source(None, 'root-a')) == chain_key(keys, source('root-a', 'reply-ts'))
    assert chain_key(keys, source(None, 'root-a')) != chain_key(keys, source(None, 'root-b'))


def test_channel_flood_budget_still_shared():
    keys, _ = methods()
    guard = BotLoopGuard(settings=lambda: BotLoopGuardSettings(max_events=1))
    assert guard.admit(keys._bot_loop_guard_conversation(source('a')))[0]
    assert not guard.admit(keys._bot_loop_guard_conversation(source('b')))[0]


def test_non_slack_scope_unchanged():
    keys, _ = methods()
    assert chain_key(keys, source('a', platform='telegram')) == chain_key(keys, source('b', platform='telegram'))


def test_admission_and_delivered_reply_use_chain_key_budget_does_not():
    _, tree = methods()
    functions = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    def calls(name):
        return {n.func.attr for n in ast.walk(functions[name]) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert '_bot_loop_guard_chain_conversation' in calls('_admit_bot_chain')
    assert '_bot_loop_guard_chain_conversation' in calls('_note_bot_reply')
    assert '_bot_loop_guard_conversation' in calls('_admit_bot_message')
    assert '_bot_loop_guard_chain_conversation' not in calls('_admit_bot_message')
