from fastapi.testclient import TestClient


def bootstrap(client):
    response = client.get('/api/collection')
    assert response.status_code == 200
    return response


def test_cookie_scopes_a_session_without_returning_its_bearer_identifier(client, monkeypatch):
    monkeypatch.setenv('APP_ENV', 'production')
    response = bootstrap(client)
    cookie = response.headers['set-cookie']
    assert 'HttpOnly' in cookie and 'Secure' in cookie and 'SameSite=lax' in cookie
    assert client.cookies['tracefind_session'] not in response.text
    assert response.json()['passageCount'] > 0


def test_real_api_shapes_produce_citable_results_for_each_method(client):
    bootstrap(client)
    for method in ['bm25', 'semantic', 'hybrid']:
        response = client.post('/api/search', json={'query': 'webhook receipt transaction', 'method': method})
        assert response.status_code == 200
        result = response.json()['results'][0]
        source = client.get('/api/documents/' + result['documentId']).json()
        assert source['text'][result['start']:result['end']] == result['text']
        assert response.json()['version'] == 1


def test_collection_replacement_preserves_unicode_source_and_rejects_stale_writes(client):
    bootstrap(client)
    notes = 'First 😀 paragraph.\n\nThe unique test passage explains atomic receipts.'
    response = client.post('/api/collection', json={'version': 1, 'documents': [{'title': 'private-test.md', 'text': notes}]})
    assert response.status_code == 200 and response.json()['version'] == 2
    source_id = response.json()['documents'][0]['id']
    result = client.post('/api/search', json={'query': 'atomic receipts', 'method': 'bm25'}).json()['results'][0]
    assert notes[result['start']:result['end']] == result['text']
    stale = client.post('/api/collection', json={'version': 1, 'documents': [{'title': 'stale.md', 'text': 'This must not replace the current data.'}]})
    assert stale.status_code == 409
    assert client.get('/api/documents/' + source_id).json()['text'] == notes


def test_another_browser_cannot_read_a_known_uploaded_document(client):
    bootstrap(client)
    created = client.post('/api/collection', json={'version': 1, 'documents': [{'title': 'only-a.md', 'text': 'Content scoped to browser A.'}]}).json()
    other = TestClient(client.app, base_url='https://tracefind.test')
    try:
        bootstrap(other)
        assert other.get('/api/documents/' + created['documents'][0]['id']).status_code == 404
        assert other.get('/api/collection').json()['documents'][0]['title'] != 'only-a.md'
    finally:
        other.close()


def test_bad_inputs_do_not_echo_private_text_or_mutate_the_index(client):
    before = bootstrap(client).json()
    response = client.post('/api/collection', json={'version': 1, 'documents': [{'title': 'sensitive-name', 'text': 'PRIVATE_CONTENT', 'unexpected': 'PRIVATE_FIELD'}]})
    assert response.status_code == 422 and 'PRIVATE' not in response.text and 'sensitive-name' not in response.text
    assert client.get('/api/collection').json()['version'] == before['version']
    assert client.post('/api/search', json={'query': '  '}).status_code == 422
    assert client.post('/api/search', json={'query': 'x', 'method': 'unknown'}).status_code == 422
    assert client.post('/api/search', json={'query': 'x', 'limit': 100}).status_code == 422
    assert client.post('/api/search', content=b'{"query":"\\ud800"}', headers={'Content-Type': 'application/json'}).status_code == 422


def test_cross_site_writes_and_non_json_are_rejected_before_processing(client):
    bootstrap(client)
    assert client.post('/api/search', json={'query': 'x'}, headers={'Origin': 'https://foreign.test'}).status_code == 403
    assert client.post('/api/search', json={'query': 'x'}, headers={'Sec-Fetch-Site': 'cross-site'}).status_code == 403
    assert client.post('/api/search', content='{}', headers={'Content-Type': 'text/plain'}).status_code == 415


def test_streamed_body_limit_is_enforced_even_without_content_length(client):
    bootstrap(client)
    response = client.post('/api/collection', content=iter([b'x' * 400000, b'x' * 200001]), headers={'Content-Type': 'application/json'})
    assert response.status_code == 413


def test_uninitialized_client_cannot_search_or_read_sources(client):
    assert client.post('/api/search', json={'query': 'webhooks'}).status_code == 401
    assert client.get('/api/documents/unknown').status_code == 401


def test_reset_uses_current_version_and_restores_samples(client):
    bootstrap(client)
    client.post('/api/collection', json={'version': 1, 'documents': [{'title': 'custom.md', 'text': 'A small replacement document.'}]})
    restored = client.post('/api/reset', json={'version': 2})
    assert restored.status_code == 200 and restored.json()['version'] == 3
    assert len(restored.json()['documents']) == 5


def test_health_and_static_headers_expose_no_session_data(client):
    health = client.get('/api/health')
    assert health.status_code == 200 and health.json()['dimensions'] == 32
    page = client.get('/')
    assert page.status_code == 200 and page.headers['x-content-type-options'] == 'nosniff'
    assert "script-src 'self'" in page.headers['content-security-policy']
