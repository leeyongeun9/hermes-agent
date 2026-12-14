"""A LOCAL Bot Chat reset after compression exhaustion keeps taking deliveries.

``_hmwa_rotate_exhausted_session`` → ``_reset_and_retarget_local`` rotates the Bot Chat's route to a
fresh transcript but keeps the FIFO owner, and the "Bot Chat" title stays on the reset row (the
title lookup still finds it, test_peer_dm_bot_chat_context_overflow). A producer (cron
``deliver: bot-chat``, ``deliver_to_live_owner``) pins that row via ``find_canonical_live_owner``;
the door compared the pin with the route's fresh transcript and refused every later delivery
``admission_conflict`` for good — a profile's cron results stopped reaching its Bot Chat.
"""
from pathlib import Path

import pytest

from tests.gateway import test_peer_dm_bot_chat_headless as _headless_gateway
from tests.gateway.test_bot_chat_unadoptable_local_title import _deliver

headless = _headless_gateway.headless


@pytest.mark.asyncio
async def test_a_delivery_pinned_to_the_reset_local_bot_chat_lands_on_its_fresh_transcript(headless):
    from gateway.session_automation import reset_and_rehome_messages
    from persistence_assembly import store_location
    from bots.live_delivery import _bot_chat_tip
    from tests.waiting import async_wait_until

    authority = headless.authority
    db = authority.persistence
    first = await _deliver(authority, 'a')  # mints the local Bot Chat
    sid = first['session_id']
    await async_wait_until(lambda: len(headless.executed) == 1, timeout=10, interval=.05)
    route = authority.sessions[sid].route
    old_entry = authority.runner.session_store.lookup_by_session_key(route)

    entry, release = await reset_and_rehome_messages(authority.runner, route, old_entry.session_id)
    release()
    assert entry is not None and entry.session_id != old_entry.session_id
    home = Path(store_location(db.scope)).parent.resolve()
    assert db.sessions.get_by_title('Bot Chat').session_id == sid
    assert _bot_chat_tip(home) != entry.session_id, 'the producer still pins the reset row'

    second = await _deliver(authority, 'b')  # was AuthorityRefusal('admission_conflict')
    assert second['status'] in ('queued', 'claimed', 'settled'), second
    assert second['session_id'] == sid, 'same Bot Chat (FIFO owner), not a newly minted one'
    await async_wait_until(lambda: len(headless.executed) == 2, timeout=10, interval=.05)
    assert db.sessions.get_by_title('Bot Chat').session_id == sid
