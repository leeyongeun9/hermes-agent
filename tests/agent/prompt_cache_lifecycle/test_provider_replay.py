"""Synthetic provider capability contracts, no sockets or accounts."""
from types import SimpleNamespace as NS
from unittest.mock import Mock
from agent.prompt_cache_lifecycle.warmer import PromptCacheWarmer


def test_bound_provider_replay_bypasses_generic_options_and_preserves_request():
    binding = object()
    client = NS(prompt_cache_replay_binding=lambda response: binding,
                replay_prompt_cache=Mock(return_value='synthetic'))
    warmer = PromptCacheWarmer(NS(client=client, api_mode='chat_completions', model='claude-opus-5-5'))
    from agent.prompt_cache_replay import bind_prompt_cache_replay
    class Response: pass
    response = Response()
    bind_prompt_cache_replay(response, client, binding)
    selected, refusal = warmer._replay_client({'model':'claude-opus-5-5'}, response=response)
    assert refusal is None and selected is client
    run = NS(api_kwargs={'model':'claude-opus-5-5','messages':[], 'max_tokens':100},
             model='claude-opus-5-5', api_mode='chat_completions', replay_binding=binding)
    warmer._with_aux_hooks = lambda run, client, kwargs, call: call()
    assert warmer._send_with(run, client) == 'synthetic'
    kw = client.replay_prompt_cache.call_args.kwargs
    assert kw['binding'] is binding and kw['max_output_tokens'] == 1
    assert kw['request']['max_tokens'] == 1
    assert 'extra_headers' not in kw['request']
    assert run.api_kwargs['max_tokens'] == 100


def test_provider_without_response_binding_fails_closed():
    client = NS(prompt_cache_replay_binding=lambda response: None, replay_prompt_cache=Mock())
    warmer = PromptCacheWarmer(NS(client=client, api_mode='chat_completions', model='claude-opus-5-5'))
    assert warmer._replay_client({}, response=object())[1] is not None
    assert warmer._replay_client({})[1] is not None
    client.replay_prompt_cache.assert_not_called()

def test_stream_transfer_keeps_capability_out_of_serialization():
    from agent.prompt_cache_replay import bind_prompt_cache_replay, transfer_prompt_cache_replay, prompt_cache_replay_binding
    class Response:
        def model_dump(self):
            return dict(vars(self))
    stream, response = Response(), Response()
    owner, binding = object(), object()
    assert bind_prompt_cache_replay(stream, owner, binding)
    transfer_prompt_cache_replay(stream, response)
    assert prompt_cache_replay_binding(response, owner) is binding
    assert prompt_cache_replay_binding(response, object()) is None
    assert response.model_dump() == {}


def test_bound_replay_never_refreshes_live_credentials_or_retries():
    client = NS(replay_prompt_cache=Mock(side_effect=ValueError('synthetic')))
    agent = NS(_refresh_request_credentials=Mock())
    warmer = PromptCacheWarmer(agent)
    run = NS(client=client, replay_binding=object(), api_kwargs={'max_tokens':10},
             model='claude-opus-5-5', api_mode='chat_completions')
    warmer._with_aux_hooks = lambda run, client, kwargs, call: call()
    try:
        warmer._send(run)
    except ValueError:
        pass
    else:
        assert False
    client.replay_prompt_cache.assert_called_once()
    agent._refresh_request_credentials.assert_not_called()
