from concurrent.futures import ThreadPoolExecutor
import pytest
from tracefind.sessions import SessionError, SessionStore


def test_expiry_capacity_and_unknown_tokens_do_not_replace_active_sessions():
    now = [1000]
    store = SessionStore('sample', max_sessions=1, clock=lambda: now[0])
    first, created = store.get(None, create=True)
    assert created
    with pytest.raises(SessionError) as error:
        store.get('unknown', create=True)
    assert error.value.status == 503
    now[0] += 1801
    with pytest.raises(SessionError) as error:
        store.get(first.token)
    assert error.value.status == 401
    second, _ = store.get(None, create=True)
    assert second.token != first.token


def test_rate_reservations_expire_without_changing_collections():
    now = [1000]
    store = SessionStore('sample', clock=lambda: now[0])
    session, _ = store.get(None, create=True)
    for _ in range(30):
        store.reserve(session, 'searches')
    with pytest.raises(SessionError) as error:
        store.reserve(session, 'searches')
    assert error.value.status == 429
    now[0] += 61
    store.reserve(session, 'searches')
    assert session.index == 'sample'


def test_concurrent_collection_replacements_have_one_winner():
    store = SessionStore('sample')
    session, _ = store.get(None, create=True)
    def replace(value):
        try:
            store.replace(session, value, 1)
            return 'saved'
        except SessionError as error:
            return error.status
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(replace, ['first', 'second']))
    assert sorted(results, key=str) == sorted(['saved', 409], key=str)
    assert session.version == 2
