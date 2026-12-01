const $ = id => document.getElementById(id);
const node = (tag, className, text) => {const element = document.createElement(tag); if (className) element.className = className; if (text !== undefined) element.textContent = text; return element;};
const characters = text => Array.from(text).length;
let collection = null, method = 'hybrid', busy = false, lastReport = null, staged = [];
async function api(path, body) {
  const response = await fetch(path, {credentials: 'same-origin', ...(body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)})});
  let data;
  try {data = await response.json();} catch {throw new Error('The search service is warming up or unavailable. Try reloading in a moment.');}
  if (!response.ok) throw new Error(data.error || 'The request could not be completed.');
  return data;
}
function error(message) {$('error-text').textContent = message; $('error').hidden = !message;}
function setBusy(value, message = '') {
  busy = value;
  for (const selector of ['#search-submit', '#query', '#result-limit', '#upload-open', '#upload-mobile', '#sample-reset', '#replace', '#files', '#document-title', '#document-text', '#paste-form button', '#upload-close', '.staged-list button', '[data-method]', '[data-query]']) document.querySelectorAll(selector).forEach(control => control.disabled = value || (control.id === 'replace' && !staged.length));
  $('status').textContent = message; $('status').hidden = !message;
  $('results').setAttribute('aria-busy', String(value));
}
function showCollection(data) {
  collection = data; $('document-count').textContent = data.documents.length; $('passage-count').textContent = data.passageCount;
  $('expiry').textContent = `Expires at ${new Date(data.expiresAt).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})}. Your browser-specific index is kept in memory.`;
  $('source-list').replaceChildren();
  for (const document of data.documents) {
    const item = node('li'); const button = node('button', 'source-link');
    const icon = node('span', 'file-icon', '▤'); icon.setAttribute('aria-hidden', 'true');
    const text = node('span', 'file-label'); text.append(node('strong', '', document.title), node('small', '', `${document.characters.toLocaleString()} characters`));
    button.append(icon, text); button.addEventListener('click', () => openSource(document.id)); item.append(button); $('source-list').append(item);
  }
}
function scoreLabel(value, kind) {return kind === 'semantic' ? `cosine ${value.toFixed(3)}` : kind === 'bm25' ? `BM25 ${value.toFixed(3)}` : `RRF ${value.toFixed(4)}`;}
async function search() {
  if (busy || !collection || !$('query').value.trim()) return;
  setBusy(true, 'Retrieving passages…'); error(''); $('empty').hidden = true;
  try {
    const report = await api('/api/search', {query: $('query').value.trim(), method, limit: Number($('result-limit').value)});
    if (report.version !== collection.version) throw new Error('The collection changed in another tab. Reload the workspace before searching again.');
    lastReport = report; $('results').replaceChildren();
    $('results-title').textContent = `${report.results.length} ${report.results.length === 1 ? 'passage' : 'passages'} to inspect`;
    $('results-meta').textContent = `“${report.query}” · ${({hybrid: 'Hybrid rank fusion', semantic: 'Semantic similarity', bm25: 'Keyword · BM25'})[report.method]} · ${report.elapsedMs} ms server retrieval · v${report.version}`;
    for (const [index, passage] of report.results.entries()) {
      const card = node('article', 'result-card');
      const top = node('div', 'result-top'); const title = node('div', 'result-source');
      title.append(node('span', 'result-rank', String(index + 1).padStart(2, '0')), node('h3', '', passage.title));
      top.append(title, node('span', 'score', scoreLabel(passage.score, report.method)));
      const excerpt = node('p', 'excerpt', passage.text);
      const foot = node('div', 'result-bottom'); const details = node('span', '', `Characters ${passage.start + 1}–${passage.end} · keyword rank ${passage.bm25Rank ?? '—'} · semantic rank ${passage.semanticRank ?? '—'}`);
      const button = node('button', 'source-button', 'Inspect source'); button.setAttribute('aria-label', `Inspect source: ${passage.title}, result ${index + 1}`); button.addEventListener('click', () => openSource(passage.documentId, passage));
      foot.append(details, button); card.append(top, excerpt, foot); $('results').append(card);
    }
    $('empty').hidden = report.results.length > 0; $('export').disabled = false;
  } catch (failure) {error(failure.message);}
  finally {setBusy(false);}
}
async function openSource(id, passage = null) {
  try {
    const document = await api(`/api/documents/${encodeURIComponent(id)}`);
    $('source-title').textContent = document.title;
    const characters = Array.from(document.text); // API offsets count Unicode code points, not UTF-16 units.
    $('source-text').replaceChildren();
    if (passage) {
      const quoted = characters.slice(passage.start, passage.end).join('');
      if (quoted !== passage.text) throw new Error('The source changed. Reload the workspace before inspecting this result.');
      $('source-location').textContent = `Selected passage · characters ${passage.start + 1}–${passage.end} · exact source match`;
      $('source-text').append(node('span', '', characters.slice(0, passage.start).join('')), node('mark', '', quoted), node('span', '', characters.slice(passage.end).join('')));
    } else {$('source-location').textContent = `${characters.length.toLocaleString()} characters · original plain text`; $('source-text').textContent = document.text;}
    $('source-dialog').showModal();
    requestAnimationFrame(() => $('source-text').querySelector('mark')?.scrollIntoView({block: 'center'}));
  } catch (failure) {error(failure.message);}
}
function renderStaged() {
  $('staged-list').replaceChildren();
  staged.forEach((document, index) => {
    const item = node('li'); item.append(node('span', '', document.title), node('small', '', `${characters(document.text).toLocaleString()} chars`));
    const remove = node('button', '', 'Remove'); remove.addEventListener('click', () => {staged.splice(index, 1); renderStaged();}); item.append(remove); $('staged-list').append(item);
  });
  $('staged-count').textContent = staged.length ? `${staged.length} documents · ${staged.reduce((n, d) => n + characters(d.text), 0).toLocaleString()} characters staged` : 'No documents staged';
  $('replace').disabled = !staged.length || busy;
}
function stage(documents) {
  const next = [...staged, ...documents];
  if (next.length > 20 || next.reduce((n, d) => n + characters(d.text), 0) > 120000) throw new Error('Stage up to 20 documents and 120,000 total characters.');
  if (next.some(d => !d.title.trim() || characters(d.title) > 120 || !d.text.trim() || characters(d.text) > 25000)) throw new Error('Each document needs a name and 1–25,000 text characters.');
  staged = next; renderStaged(); $('upload-error').hidden = true;
}
function uploadError(message) {$('upload-error').textContent = message; $('upload-error').hidden = false;}
$('search-form').addEventListener('submit', event => {event.preventDefault(); search();});
document.querySelectorAll('[data-method]').forEach(button => button.addEventListener('click', () => {method = button.dataset.method; document.querySelectorAll('[data-method]').forEach(control => control.setAttribute('aria-pressed', String(control === button))); search();}));
document.querySelectorAll('[data-query]').forEach(button => button.addEventListener('click', () => {$('query').value = button.dataset.query; search();}));
$('result-limit').addEventListener('change', search);
$('reload').addEventListener('click', () => location.reload());
$('source-close').addEventListener('click', () => $('source-dialog').close());
$('upload-open').addEventListener('click', () => $('upload-dialog').showModal());
$('upload-mobile').addEventListener('click', () => $('upload-dialog').showModal());
$('upload-close').addEventListener('click', () => $('upload-dialog').close());
$('help-open').addEventListener('click', () => $('help-dialog').showModal());
$('help-close').addEventListener('click', () => $('help-dialog').close());
$('files').addEventListener('change', async event => {
  try {
    const files = [...event.target.files]; const documents = [];
    for (const file of files) {
      if (!/\.(txt|md)$/i.test(file.name) || file.size > 100000) throw new Error('Choose UTF-8 .txt/.md files under 100 KB each.');
      documents.push({title: file.name, text: new TextDecoder('utf-8', {fatal: true}).decode(await file.arrayBuffer())});
    }
    stage(documents);
  } catch (failure) {uploadError(failure instanceof TypeError ? 'A file was not valid UTF-8 text.' : failure.message);}
  finally {event.target.value = '';}
});
$('paste-form').addEventListener('submit', event => {event.preventDefault(); try {stage([{title: $('document-title').value.trim(), text: $('document-text').value}]); $('paste-form').reset();} catch (failure) {uploadError(failure.message);}});
$('replace').addEventListener('click', async () => {
  if (busy || !staged.length || !collection) return;
  setBusy(true, 'Building the new passage index…');
  let changed = false;
  try {const result = await api('/api/collection', {version: collection.version, documents: staged}); showCollection(result); staged = []; renderStaged(); $('upload-dialog').close(); changed = true;}
  catch (failure) {uploadError(failure.message);}
  finally {setBusy(false);}
  if (changed) await search();
});
$('sample-reset').addEventListener('click', async () => {
  if (busy || !collection || !confirm('Replace this temporary collection with the original sample documents? Keep your original files if you need them.')) return;
  setBusy(true, 'Restoring the sample index…'); let changed = false;
  try {showCollection(await api('/api/reset', {version: collection.version})); changed = true;}
  catch (failure) {error(failure.message);}
  finally {setBusy(false);}
  if (changed) await search();
});
$('export').addEventListener('click', () => {
  if (!lastReport) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify({...lastReport, scoreNote: 'Ranking signals, not confidence.', sourceOffsets: 'Unicode code points, zero-based, end-exclusive'}, null, 2)], {type: 'application/json'}));
  const link = node('a'); link.href = url; link.download = 'tracefind-results.json'; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
});
setBusy(true, 'Preparing the sample collection…');
try {
  const [data, health] = await Promise.all([api('/api/collection'), api('/api/health')]); showCollection(data);
  $('model-status').textContent = 'Potion 8M · ready'; $('model-detail').textContent = `${health.dimensions} dimensions · CPU inference`;
} catch (failure) {$('model-status').textContent = 'Connection unavailable'; error(failure.message);}
finally {setBusy(false);}
if (collection) await search();
