"""Profile isolation for asynchronous BDH writes; never contacts a live vault."""
import importlib.util
import threading
from pathlib import Path

from agent import secret_scope

_spec = importlib.util.spec_from_file_location("bridge_async_scope", Path(__file__).with_name("__init__.py"))
bridge = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bridge)


def test_async_write_inherits_default_profile_scope_under_multiplex(monkeypatch):
    sent, completed = [], []
    monkeypatch.setattr(secret_scope, "_MULTIPLEX_ACTIVE", True)
    monkeypatch.setenv("BDH_VAULT_ID", "other-profile-vault")
    if hasattr(secret_scope, "_LAUNCH_BODY_SCOPE"):
        monkeypatch.setattr(secret_scope, "_LAUNCH_BODY_SCOPE", secret_scope.ContextVar("test_launch_scope", default=None))
    monkeypatch.setattr(bridge, "_bdh_request", lambda endpoint, payload, **kwargs: sent.append(payload) or {})
    token = secret_scope.set_secret_scope({})
    try:
        worker = bridge._bdh_query_async("query", source="assistant_response", on_complete=lambda: completed.append(True))
        worker.join(3)
    finally:
        secret_scope.reset_secret_scope(token)
    assert not worker.is_alive()
    assert sent == [{"query": "query", "source": "assistant_response"}]
    assert completed == [True]


def test_concurrent_profiles_keep_dispatch_scope_and_explicit_vault_wins(monkeypatch):
    sent = []
    release = threading.Event()
    monkeypatch.setattr(secret_scope, "_MULTIPLEX_ACTIVE", True)
    if hasattr(secret_scope, "_LAUNCH_BODY_SCOPE"):
        monkeypatch.setattr(secret_scope, "_LAUNCH_BODY_SCOPE", secret_scope.ContextVar("test_launch_scope", default=None))
    original = bridge._resolve_vault_id

    def delayed_resolve(explicit):
        assert release.wait(3)
        return original(explicit)

    monkeypatch.setattr(bridge, "_resolve_vault_id", delayed_resolve)
    monkeypatch.setattr(bridge, "_bdh_request", lambda endpoint, payload, **kwargs: sent.append(payload) or {})
    workers = []
    for query, profile_vault, explicit in [
        ("profile-a", "vault-a", None),
        ("profile-b", "vault-b", None),
        ("explicit", "vault-a", "vault-explicit"),
    ]:
        token = secret_scope.set_secret_scope({"BDH_VAULT_ID": profile_vault})
        try:
            workers.append(bridge._bdh_query_async(query, source="session_synthesis", vault_id=explicit))
        finally:
            secret_scope.reset_secret_scope(token)
    release.set()
    for worker in workers:
        worker.join(3)
        assert not worker.is_alive()
    assert {item["query"]: item["vault_id"] for item in sent} == {
        "profile-a": "vault-a", "profile-b": "vault-b", "explicit": "vault-explicit"
    }


def test_unscoped_multiplex_write_fails_closed(monkeypatch):
    sent, done = [], []
    monkeypatch.setattr(secret_scope, "_MULTIPLEX_ACTIVE", True)
    if hasattr(secret_scope, "_LAUNCH_BODY_SCOPE"):
        monkeypatch.setattr(secret_scope, "_LAUNCH_BODY_SCOPE", secret_scope.ContextVar("test_launch_scope", default=None))
    monkeypatch.setenv("BDH_VAULT_ID", "other-profile-vault")
    monkeypatch.setattr(bridge, "_bdh_request", lambda *args, **kwargs: sent.append(args))
    worker = bridge._bdh_query_async("query", source="assistant_response", on_complete=lambda: done.append(True))
    worker.join(3)
    assert not worker.is_alive()
    assert sent == []
    assert done == [True]
