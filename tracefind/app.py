from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import time
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .encoder import MODEL_ID, MODEL_REVISION, load_encoder
from .retrieval import RetrievalIndex
from .sessions import SessionError, SessionStore

ROOT = Path(__file__).resolve().parents[1]
COOKIE = 'tracefind_session'


class InputDocument(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1, max_length=25000)

    @field_validator('title', 'text')
    @classmethod
    def valid_text(cls, value):
        if not value.strip() or any(ord(c) < 32 and c not in '\n\r\t' for c in value):
            raise ValueError('Use nonempty plain text without control characters.')
        try:
            value.encode('utf-8')
        except UnicodeEncodeError:
            raise ValueError('Use valid Unicode text.') from None
        return value


class CollectionInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1, strict=True)
    documents: list[InputDocument] = Field(min_length=1, max_length=20)


class VersionInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1, strict=True)


class SearchInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    query: str = Field(min_length=1, max_length=300)
    method: Literal['bm25', 'semantic', 'hybrid'] = 'hybrid'
    limit: int = Field(default=5, ge=1, le=10, strict=True)

    @field_validator('query')
    @classmethod
    def valid_query(cls, value):
        if not value.strip():
            raise ValueError('Enter a search query.')
        try:
            value.encode('utf-8')
        except UnicodeEncodeError:
            raise ValueError('Use valid Unicode text.') from None
        return value.strip()


class RequestGuard:
    """Bound streamed JSON before parsing, reject cross-site writes, add response headers."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        headers = dict(scope.get('headers', []))
        if scope['path'].startswith('/api/') and scope['method'] == 'POST':
            origin = headers.get(b'origin', b'').decode('latin1')
            parsed = urlsplit(origin)
            if (origin and (parsed.scheme not in ('http', 'https') or parsed.netloc != headers.get(b'host', b'').decode('latin1'))) or headers.get(b'sec-fetch-site') == b'cross-site':
                return await JSONResponse({'error': 'Cross-site changes are not allowed.'}, status_code=403)(scope, receive, send)
            if headers.get(b'content-type', b'').split(b';')[0].strip().lower() != b'application/json':
                return await JSONResponse({'error': 'Use application/json.'}, status_code=415)(scope, receive, send)
            messages, size = [], 0
            while True:
                event = await receive()
                if event['type'] == 'http.disconnect':
                    return
                size += len(event.get('body', b''))
                if size > 600000:
                    return await JSONResponse({'error': 'Collection payload is too large.'}, status_code=413)(scope, receive, send)
                messages.append(event)
                if not event.get('more_body', False):
                    break
            original_receive = receive
            async def replay():
                return messages.pop(0) if messages else await original_receive()
            receive = replay
        async def secured_send(event):
            if event['type'] == 'http.response.start':
                event['headers'] = list(event.get('headers', [])) + [
                    (b'x-content-type-options', b'nosniff'), (b'referrer-policy', b'no-referrer'),
                    (b'cache-control', b'no-store'),
                    (b'content-security-policy', b"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'self'; form-action 'self'")]
            await send(event)
        await self.app(scope, receive, secured_send)


def create_app(encoder=None, store=None):
    @asynccontextmanager
    async def lifespan(app):
        embedding_model = encoder if encoder is not None else load_encoder()
        samples = json.loads((ROOT / 'data/samples.json').read_text(encoding='utf-8'))
        starter = RetrievalIndex(samples, embedding_model)
        app.state.encoder = embedding_model
        app.state.store = store if store is not None else SessionStore(starter)
        yield

    app = FastAPI(title='Tracefind', lifespan=lifespan, docs_url=None, redoc_url=None)
    app.add_middleware(RequestGuard)

    @app.exception_handler(SessionError)
    async def session_error(_request, error):
        return JSONResponse({'error': str(error)}, status_code=error.status)

    from fastapi.exceptions import RequestValidationError
    @app.exception_handler(RequestValidationError)
    async def validation_error(_request, _error):
        # Pydantic's default error detail can echo the uploaded input. Keep it out of responses/logs.
        return JSONResponse({'error': 'Invalid input. Use 1–20 plain-text documents, each up to 25,000 characters; queries up to 300 characters.'}, status_code=422)

    def session(request, create=False):
        return app.state.store.get(request.cookies.get(COOKIE), create=create)

    def collection_data(current):
        return {'version': current.version, 'expiresAt': int(current.expires_at * 1000),
                'documents': [{'id': d.id, 'title': d.title, 'characters': len(d.text)} for d in current.index.documents],
                'passageCount': len(current.index.passages), 'characterCount': sum(len(d.text) for d in current.index.documents)}

    @app.get('/api/health')
    def health():
        return {'service': 'Tracefind', 'status': 'ready', 'model': MODEL_ID, 'revision': MODEL_REVISION,
                'dimensions': int(app.state.store.starter.vectors.shape[1])}

    @app.get('/api/collection')
    def collection(request: Request, response: Response):
        current, created = session(request, create=True)
        if created:
            response.set_cookie(COOKIE, current.token, httponly=True, secure=os.getenv('APP_ENV') == 'production', samesite='lax', max_age=1800, path='/')
        with app.state.store.lock:
            return collection_data(current)

    @app.post('/api/collection')
    def replace_collection(body: CollectionInput, request: Request):
        current, _ = session(request)
        app.state.store.reserve(current, 'replacements')
        try:
            index = RetrievalIndex([document.model_dump() for document in body.documents], app.state.encoder)
        except ValueError as error:
            return JSONResponse({'error': str(error)}, status_code=422)
        app.state.store.replace(current, index, body.version)
        with app.state.store.lock:
            return collection_data(current)

    @app.post('/api/reset')
    def reset_collection(body: VersionInput, request: Request):
        current, _ = session(request)
        app.state.store.reserve(current, 'replacements')
        app.state.store.replace(current, app.state.store.starter, body.version)
        with app.state.store.lock:
            return collection_data(current)

    @app.post('/api/search')
    def search(body: SearchInput, request: Request):
        current, _ = session(request)
        app.state.store.reserve(current, 'searches')
        with app.state.store.lock:
            index, version = current.index, current.version
        started = time.perf_counter()
        results = index.search(body.query, body.method, body.limit)
        return {'query': body.query, 'method': body.method, 'version': version, 'results': results,
                'elapsedMs': round((time.perf_counter() - started) * 1000, 2), 'model': MODEL_ID}

    @app.get('/api/documents/{document_id}')
    def source(document_id: str, request: Request):
        current, _ = session(request)
        with app.state.store.lock:
            document = next((d for d in current.index.documents if d.id == document_id), None)
        if not document:
            return JSONResponse({'error': 'This source is not in your current collection.'}, status_code=404)
        return {'id': document.id, 'title': document.title, 'text': document.text}

    app.mount('/', StaticFiles(directory=ROOT / 'static', html=True), name='static')
    return app


app = create_app()
