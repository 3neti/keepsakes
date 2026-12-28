document.querySelector('#privacy').onclick = () => document.querySelector('#about').showModal();
for (const button of document.querySelectorAll('[data-dialog]')) {
  button.onclick = () => document.getElementById(button.dataset.dialog).showModal();
}
for (const close of document.querySelectorAll('dialog button')) {
  close.onclick = () => close.closest('dialog').close();
}

const byId = id => document.getElementById(id);
const search = document.querySelector('input');
const grid = document.querySelector('.grid');
const scope = byId('scope');
const results = byId('results');
const hits = byId('hits');
const title = document.querySelector('h1');
let controller, timer;
let offset = 0;

function resultLink(row) {
  const link = document.createElement('a');
  link.href = row.url;
  for (const [tag, value] of [['small', row.collection], ['strong', row.title], ['span', row.excerpt]]) {
    const node = document.createElement(tag);
    node.textContent = value;
    link.append(node);
  }
  return link;
}

async function find(query, signal) {
  try {
    const response = await fetch('/search', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({query, offset, port: Number(scope.value)}),
      cache: 'no-store', signal
    });
    if (!response.ok) throw new Error();
    const {total, rows, missing} = await response.json();
    if (signal.aborted) return;
    const end = offset + rows.length;
    const summary = total ? `${offset + 1}–${end} of ${total} matching pages` : 'No matching pages. Try fewer words.';
    byId('summary').classList.toggle('ks-empty', !total);
    byId('summary').textContent = summary + (missing.length ? ' Index unavailable for ' + missing.join(', ') + '.' : '');
    hits.replaceChildren(...rows.map(resultLink));
    byId('pager').hidden = total <= 15;
    byId('prev').disabled = !offset;
    byId('next').disabled = end >= total;
  } catch (error) {
    if (!signal.aborted) byId('summary').textContent = 'Search unavailable. Try again after refreshing the library.';
  }
}

function update(start = 0) {
  clearTimeout(timer);
  controller?.abort();
  offset = start;
  const query = search.value.trim();
  const active = Boolean(query);
  let matches = 0;
  for (const card of grid.querySelectorAll('article')) {
    const link = card.querySelector('.open');
    const inScope = scope.value === '0' || link?.pathname === '/view/' + scope.value + '/';
    card.hidden = active && (!inScope || !card.textContent.toLowerCase().includes(query.toLowerCase()));
    if (!card.hidden) matches++;
  }
  grid.hidden = active && !matches;
  results.hidden = !active;
  byId('dashboard-panels').hidden = active;
  document.querySelector('.collection-heading').hidden = active;
  title.textContent = active ? 'Search results' : 'Your library';
  hits.replaceChildren();
  byId('pager').hidden = true;
  if (!active) {
    scope.value = '0';
    return;
  }
  byId('summary').textContent = 'Searching…';
  controller = new AbortController();
  timer = setTimeout(() => find(query, controller.signal), 180);
}
function clearSearch() {
  search.value = '';
  update();
  search.focus();
}
search.oninput = () => update();
scope.onchange = () => update();
byId('clear').onclick = clearSearch;
for (const [id, step] of [['prev', -15], ['next', 15]]) {
  byId(id).onclick = () => {
    update(Math.max(0, offset + step));
    results.scrollIntoView({block: 'start'});
  };
}
document.addEventListener('keydown', event => {
  if (document.querySelector('dialog[open], .pswp')) return;
  if (event.key === 'Escape' && !results.hidden) clearSearch();
  if (event.key === '/' && document.activeElement !== search) {
    event.preventDefault();
    search.focus();
  }
});
window.addEventListener('pageshow', () => update(offset));
