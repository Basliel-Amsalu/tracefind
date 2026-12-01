# Tracefind

**Find the passage. Keep the proof.** A Python retrieval lab that compares BM25 keyword search, local embedding search and reciprocal-rank fusion. Every result links to an exact character span in its source document. There is no generated answer to mistake for evidence.

## Status

Live app: https://tracefind.onrender.com/ — deployed on Render Free in the owner-confirmed workspace without a payment method. Hosted HTTP checks verified all three retrieval methods, exact source spans, indexing, Unicode text, separate browser sessions and stale-version rejection. The live browser verified semantic search and source inspection. Twenty automated tests pass. Real-model smoke checks ran three original sample queries through all three retrieval methods, verified source spans, and found the intended source within the top three results. These are functional integration checks, not a general accuracy benchmark.

Browser checks verified all ranking modes, empty results, staged text indexing, Unicode source highlighting and responsive layout without horizontal overflow. The Linux Docker CI check passed under a 512 MB memory limit and ran the real-model HTTP smoke script. No paid inference API, GPU, database service or secret is required by the app.

## What you can do

- Search five original software-engineering sample documents, or replace the collection with your own UTF-8 `.txt`/`.md` files or pasted text.
- Compare keyword, semantic and hybrid ranking for the same query. Inspect the component ranks instead of comparing incompatible score scales.
- Open the original source with the exact passage highlighted, including correct Unicode character positions.
- Export a JSON search report with query, method, scores, ranks and source excerpts.
- Restore the sample collection at any point. Uploaded collections are temporary, scoped to a browser session and held in server memory.

## Run locally

Python 3.13 is used for development and the Docker image.

```sh
python -m venv .venv
# Windows: .venv\Scripts\python.exe; Linux/macOS: .venv/bin/python
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m uvicorn tracefind.app:app --host 127.0.0.1 --port 4178 --no-access-log
```

Run commands with the virtual environment's Python. The first server start downloads the pinned public model into ignored `.model-cache/`; later starts use the cache. Browser: http://127.0.0.1:4178

```sh
python scripts/smoke.py http://127.0.0.1:4178
```

The smoke script sends only this project's original non-sensitive sample material. It verifies the real model over HTTP, collection isolation and stale-version rejection. Unit/API tests use deterministic fake vectors, clearly separate from live embedding verification. They do not download models or call an inference service.

## Architecture walkthrough

1. **Source preparation.** `tracefind/retrieval.py` creates deterministic source IDs and up-to-700-character windows with up to 100 characters of overlap. Window starts/ends prefer word boundaries. Every passage stores its exact zero-based, end-exclusive Unicode character offsets. The original text is preserved.
2. **Keyword ranking.** BM25 is implemented directly with `k1=1.2`, `b=0.75`, passage document frequencies and an explicit length normalization term. The small numerical test checks an independent hand-calculated example.
3. **Semantic ranking.** `tracefind/encoder.py` loads the public, MIT-licensed [Potion base 8M](https://huggingface.co/minishlab/potion-base-8M) model through [Model2Vec](https://github.com/MinishLab/model2vec), pinned to revision `bf8b056651a2c21b8d2565580b8569da283cab23`. Normalized 256-dimensional vectors are compared by dot product, equivalent to cosine similarity. Weights run on CPU in this process; text is not sent to an inference API.
4. **Hybrid ranking.** Reciprocal-rank fusion adds `1/(60 + rank)` from each method's top 50 positive-scoring passages. Missing ranks add nothing. A score is a ranking signal, not a calibrated probability or proof that a source answers the question.
5. **Scoped sessions.** `tracefind/sessions.py` stores at most eight 30-minute sessions. An opaque HttpOnly cookie scopes collections. Index replacement uses a version check so a concurrent upload cannot silently overwrite a newer collection. Indexes are immutable snapshots during searches.
6. **Bounded API.** `tracefind/app.py` bounds streamed JSON before parsing, validates plain text, rejects cross-site writes and keeps validation errors from echoing uploaded content. Search/source routes require the session cookie; bearer identifiers are not returned in JSON. Security headers restrict client code to same-origin assets.
7. **Inspection UI.** Buildless HTML/CSS/JavaScript render user content with `textContent`. The source inspector converts strings to Unicode code points before slicing, so emoji do not shift highlights. The UI labels every score type and the exact query behind retained results.

The five sample documents are original demonstration content written for this project, not a production document corpus. The model is compact and uses static token embeddings rather than contextual generation. It can struggle with negation, rare identifiers, other languages and subtle context. Inputs are capped at 512 model tokens; passage text is still shown in full in the source inspector.

## Temporary data and limits

Use non-sensitive documents only. Files are uploaded to the hosting server when you choose **Replace collection**. The application does not log document/query content, write uploaded documents to disk or send them to external inference services. The hosting provider still processes requests; this is **not** end-to-end encryption or an authenticated private document vault.

- 1–20 documents; each up to 25,000 Unicode characters; up to 120,000 total characters and 400 passages.
- Queries up to 300 characters; 1–10 returned passages.
- At most 8 active sessions, with a fixed 30-minute lifetime from creation. Capacity returns a clear error instead of silently evicting another active session.
- 30 searches and 3 collection replacements per minute per session. Failed/stale replacement attempts also count.
- JSON request bodies are capped at 600 KB while streaming.

Sessions are cleaned up lazily on later requests and disappear immediately when the process restarts. Clearing cookies loses access; reopening the app after expiry starts with samples. Keep your original files. There is no permanent document storage, account system, collaboration, OCR/PDF parser or generation feature in this milestone.

## Deploy on Render Free

The checked-in `render.yaml` declares one Docker web service with `plan: free` and `/api/health`. Use a **free workspace with no payment method**. Do not select a paid instance, paid disk or database. The pinned public model is downloaded into the Docker image during build; requests do not depend on a model download.

Render's [free-service documentation](https://render.com/docs/free) describes a 15-minute idle spin-down and a cold start of about a minute. In-memory indexes disappear at restart. Without a payment method, exceeding included bandwidth/build usage suspends service/builds rather than billing overage. Keep this as a demonstration, not production storage.

The app binds to `PORT` when supplied by Render (otherwise 7860) and uses **one worker** because sessions live in process memory. `APP_ENV=production` enables Secure cookies behind the host's HTTPS endpoint. Do not add more workers without moving session state to an appropriate shared store. The Docker image runs as a non-root user; no credentials are baked into it.

```sh
docker build -t tracefind .
docker run --rm -p 7860:7860 -e APP_ENV=development tracefind
# Development override is only for localhost HTTP; hosted deployment uses production.
python scripts/smoke.py http://127.0.0.1:7860
```

The GitHub Actions workflow runs the tests, builds the Linux image, starts it under a 512 MB memory limit and runs the real-model HTTP checks. It has read-only repository permissions and does not provision paid hosting. Documentation-only changes do not repeat those builds.

## Extension exercises

- Build a labeled retrieval evaluation set with more varied sources and queries; compare recall@k and reciprocal rank before making quality claims.
- Add a contextual embedding model or reranker behind the same interface, measure memory/latency, and keep a verified free execution path.
- Test Unicode normalization, multilingual tokenization, negation and source overlaps deliberately.
- Add persistent authenticated collections only after a separate data model, access-control and free-storage design.
- Explore document-level result diversification so many overlapping passages from one source do not dominate the results.

Built by [Basliel Amsalu](https://github.com/Basliel-Amsalu). See [DESIGN.md](DESIGN.md) for the product's visual identity.

