"""Real-model HTTP checks using only original, non-sensitive sample material."""
import argparse
import http.cookiejar
import json
import time
import urllib.error
import urllib.request

parser = argparse.ArgumentParser()
parser.add_argument('base', help='Tracefind origin, e.g. https://your-service.onrender.com')
args = parser.parse_args()
base = args.base.rstrip('/')


def client():
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def call(path, body=None):
        request = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                         headers={'User-Agent': 'Tracefind-Verification/1.0', **({} if body is None else {'Content-Type': 'application/json', 'Origin': base})})
        try:
            with opener.open(request, timeout=40) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)
    return call


a, b = client(), client()
for attempt in range(60):
    try:
        status, health = a('/api/health')
        if status == 200 and health.get('status') == 'ready':
            break
    except (OSError, ValueError):
        pass
    time.sleep(2)
else:
    raise RuntimeError('The deployed service did not become ready.')
assert health['dimensions'] == 256
assert a('/api/collection')[0] == 200
cases = [('prevent duplicate events after failed deliveries', 'reliable-webhooks.md'),
         ('matching rare words and document length', 'retrieval-notes.md'),
         ('measure whether relevant passages appear near the top', 'evaluation-checklist.md')]
for query, expected in cases:
    for method in ['bm25', 'semantic', 'hybrid']:
        status, report = a('/api/search', {'query': query, 'method': method, 'limit': 3})
        assert status == 200 and report['results'], (method, status)
        assert any(p['title'] == expected for p in report['results']), (method, query)
        for passage in report['results']:
            status, source = a('/api/documents/' + passage['documentId'])
            assert status == 200 and source['text'][passage['start']:passage['end']] == passage['text']
print('Passed: nine real-model retrieval checks and exact source spans. This is not an accuracy benchmark.')
status, collection = a('/api/collection', {'version': 1, 'documents': [{'title': 'smoke-unicode.md', 'text': 'A source with emoji 😀. Atomic receipts stop repeated state changes.'}]})
assert status == 200 and collection['version'] == 2
source_id = collection['documents'][0]['id']
assert b('/api/collection')[0] == 200
assert b('/api/documents/' + source_id)[0] == 404
assert a('/api/reset', {'version': 1})[0] == 409
assert a('/api/reset', {'version': 2})[0] == 200
print('Passed: real-model indexing, Unicode text, browser isolation and stale-version rejection.')
