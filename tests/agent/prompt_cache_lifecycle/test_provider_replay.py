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

def test_host_assembled_response_supports_capability_lifetime():
    from agent.chat_completion_helpers import _StreamingCall
    from agent.prompt_cache_replay import bind_prompt_cache_replay, prompt_cache_replay_binding
    call = _StreamingCall.__new__(_StreamingCall)
    call.agent = NS()
    response = call._finish_chat_stream(NS(), 'assistant', ['synthetic'], [], {},
        'stop', 'claude-opus-5-5', None, flush_pending=lambda: None)
    owner, binding = object(), object()
    assert bind_prompt_cache_replay(response, owner, binding)
    assert prompt_cache_replay_binding(response, owner) is binding

def test_real_host_stream_assembly_to_warmer_and_response_gc(tmp_path, monkeypatch):
    import gc
    import weakref
    from agent.prompt_cache_replay import bind_prompt_cache_replay, prompt_cache_replay_binding
    from agent.prompt_cache_lifecycle import warmer as wm
    from run_agent import AIAgent
    import openai

    binding = object()
    class Client:
        HERMES_SKIP_TRANSPORT_WRAP = True
        def __init__(self):
            self.chat = NS(completions=self)
        def create(self, **kwargs):
            owner = self
            class Stream:
                response = None
                def __init__(self):
                    self.it = iter([
                        openai.types.chat.ChatCompletionChunk(id='synthetic',created=1,model='claude-opus-5-5',
                            object='chat.completion.chunk',choices=[dict(index=0,delta=dict(role='assistant',content='done'),finish_reason=None)]),
                        openai.types.chat.ChatCompletionChunk(id='synthetic',created=1,model='claude-opus-5-5',
                            object='chat.completion.chunk',choices=[dict(index=0,delta={},finish_reason='stop')])])
                def __iter__(self): return self
                def __next__(self):
                    try: return next(self.it)
                    except StopIteration:
                        bind_prompt_cache_replay(self, owner, binding)
                        raise
                def close(self): pass
            return Stream()
        def replay_prompt_cache(self, **kwargs):
            assert kwargs['binding'] is binding
            return 'warm'
        def close(self): pass
    client = Client()
    monkeypatch.setenv('HERMES_HOME',str(tmp_path/'home'))
    monkeypatch.setenv('HERMES_STREAM_RETRIES','0')
    agent = AIAgent(api_key='synthetic',base_url='https://example.invalid/v1',provider='test-provider',
        model='claude-opus-5-5',quiet_mode=True,skip_context_files=True,skip_memory=True)
    agent.api_mode='chat_completions'
    agent._interrupt_requested=False
    agent._create_request_openai_client=lambda **kwargs: client
    request=dict(model='claude-opus-5-5',messages=[dict(role='user',content='synthetic')],max_tokens=100)
    response=agent._interruptible_streaming_api_call(request)
    assert response.choices[0].message.content == 'done'
    assert prompt_cache_replay_binding(response,client) is binding
    warmer=PromptCacheWarmer(agent)
    monkeypatch.setattr(warmer,'_refusal',lambda request: None)
    monkeypatch.setattr(wm,'guaranteed_window',lambda agent: (9999999999,300))
    monkeypatch.setattr(wm,'learned_window',lambda *a: ((9999999999,300),None))
    monkeypatch.setattr(warmer,'_prompt_split',lambda response: (100000,0))
    monkeypatch.setattr(warmer,'_decide',lambda *a,**kw: NS(action='warm'))
    monkeypatch.setattr(warmer,'_arm',lambda run: setattr(warmer,'captured',run))
    monkeypatch.setattr(warmer,'_billing_snapshot',dict)
    assert warmer.start(request,response) is None
    run=warmer.captured
    assert run.client is client and run.replay_binding is binding
    ref=weakref.ref(response)
    del response
    gc.collect()
    assert ref() is None
    monkeypatch.setattr(warmer,'_with_aux_hooks',lambda run,client,kwargs,call:call())
    assert warmer._send(run) == 'warm'
