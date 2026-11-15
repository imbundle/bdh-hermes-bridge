"""Reject generated bare plan tokens without touching a real BDH service."""
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location('bridge_guard', Path(__file__).with_name('__init__.py'))
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)

@pytest.fixture
def capture(monkeypatch):
    sent = []
    monkeypatch.setattr(bridge, '_QUERY_REWRITE_ENABLED', True)
    monkeypatch.setattr(bridge, '_resolve_hook_scope', lambda *a, **k: {'vault_id': 'core', 'scoped': False, 'error': None})
    monkeypatch.setattr(bridge, '_bdh_request', lambda endpoint, payload, **kwargs: sent.append(payload) or {})
    return sent


def run(monkeypatch, message, query, search='', variants=(), store=False):
    monkeypatch.setattr(bridge, '_rewrite_query', lambda *a: {'should_retrieve': True, 'store_candidate': store, 'query': query, 'search_query': search, 'sub_queries': list(variants)})
    bridge._on_pre_llm_call(session_id='guard-test', user_message=message)


def test_removes_bare_variant_from_actual_http_payload(monkeypatch, capture):
    run(monkeypatch, 'Cerca il piano del progetto Floor Plan Studio', 'Piano Floor Plan Studio', '`IMPLEMENTATION_PLAN`', ['implementation_plan', 'floor plan roadmap'])
    assert len(capture) == 1
    assert capture[0]['query'] == 'Piano Floor Plan Studio'
    assert [v['query'] for v in capture[0]['query_variants']] == ['floor plan roadmap']


def test_bad_primary_falls_back_to_informative_original(monkeypatch, capture):
    message = 'Cerca il piano di implementazione di Floor Plan Studio'
    run(monkeypatch, message, ' IMPLEMENTATION_PLAN ', '`IMPLEMENTATION_PLAN`', store=True)
    assert capture[0]['query'] == message
    assert not capture[0].get('query_variants')
    assert bridge._turn_states['guard-test']['rewritten_query'] == message


def test_only_bare_token_skips_request_and_store(monkeypatch, capture):
    run(monkeypatch, '`IMPLEMENTATION_PLAN`', 'IMPLEMENTATION_PLAN', 'implementation_plan', store=True)
    assert capture == []
    assert bridge._turn_states['guard-test']['store_candidate'] is False


def test_bare_raw_message_is_not_stored_if_rewrite_is_off(monkeypatch, capture):
    monkeypatch.setattr(bridge, '_QUERY_REWRITE_ENABLED', False)
    bridge._on_pre_llm_call(session_id='no-rewrite', user_message='`IMPLEMENTATION_PLAN`')
    assert capture == []
    assert bridge._turn_states['no-rewrite']['store_candidate'] is False


def test_contextualized_filename_remains_available(monkeypatch, capture):
    message = 'Cerca IMPLEMENTATION_PLAN di Floor Plan Studio'
    run(monkeypatch, message, message, 'IMPLEMENTATION_PLAN Floor Plan Studio')
    assert capture[0]['query'] == message
    assert capture[0]['query_variants'][0]['query'] == 'IMPLEMENTATION_PLAN Floor Plan Studio'
