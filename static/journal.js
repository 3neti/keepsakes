// Enhance frozen MkDocs records in place. Keep the original cells, links and order.
const months = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ');
const collator = new Intl.Collator('en', {numeric: true, sensitivity: 'base'});
const missing = /^(?:—|–|-|Not recorded|No success recorded|Unknown|N\/A)?$/i;
const monetary = /^(?:Amount|Disbursed|Successful payouts|Cash instruction|Included total|Included amounts|Amount \(minor units\))$/;
const status = /^(?:Status|Observed state|Recorded status)$/;
const numeric = /^(?:Attempts|Succeeded|Redemptions|Missing amounts|Evidence)$/;
const date = /^(?:Date(?: · Manila)?|Month|Issued|Attempted|Completed|Redeemed|Expiry|Latest)$/;

function key(title, value) {
  if (missing.test(value)) return null;
  if (date.test(title)) {
    const match = value.match(/^(\d{1,2}) ([A-Z][a-z]{2}) (\d{4}) · (\d\d:\d\d)$/);
    if (match) {
      const month = months.indexOf(match[2]) + 1;
      return [match[3], String(month).padStart(2,'0'), match[1].padStart(2,'0'), match[4]].join('-');
    }
    return value;
  }
  if (monetary.test(title) || numeric.test(title)) {
    const number = value.replace(/[₱,]/g,'').trim();
    if (/^-?\d+(\.\d{1,2})?$/.test(number)) {
      const [whole, part = ''] = number.split('.');
      return BigInt(whole + part.padEnd(2, '0'));
    }
  }
  return value;
}

function badge(cell) {
  const state = cell.textContent.trim();
  if (missing.test(state) || cell.children.length) return;
  const pill = document.createElement('span');
  pill.className = 'ks-state';
  if (/^(success|succeeded|redeemed)$/i.test(state)) pill.classList.add('ks-positive');
  if (/failed|cancelled|withdrawn/i.test(state)) pill.classList.add('ks-negative');
  if (/pending|prepared|locked/i.test(state)) pill.classList.add('ks-pending');
  pill.textContent = state;
  cell.replaceChildren(pill);
}

function pesos(cents) {
  const digits = cents.padStart(3, '0');
  return '₱' + BigInt(digits.slice(0,-2)).toLocaleString('en-US') + '.' + digits.slice(-2);
}

function tableBlock(table) {
  return table.closest('.wide') || table.closest('.md-typeset__scrollwrap') || table;
}

function ledger(table, titles, enabled) {
  const body = table.tBodies[0];
  const rows = Array.from(body.rows);
  if (!rows.length || rows.some(row => row.cells.length !== titles.length)) return;
  const headers = Array.from(table.tHead.rows[0].cells);
  const values = rows.map(row => Array.from(row.cells, cell => {
    const dates = cell.querySelector('.ks-period');
    return (dates ? cell.textContent.replace(dates.textContent, '') : cell.textContent).trim();
  }));
  table.dataset.ksLedger = '';
  const note = document.createElement('div');
  note.className = 'ks-sort-note';
  note.setAttribute('role','status');
  const scope = titles.includes('Archive reference') ? 'This page only' : 'This table';
  const original = scope + ' · ' + rows.length + ' records · Original order';
  const scroll = tableBlock(table);
  if (enabled('sorting') && rows.length > 1) {
    note.textContent = original;
    scroll.before(note);
  }
  headers.forEach((header, column) => {
    const title = titles[column];
    const keys = values.map(row => key(title, row[column]));
    rows.forEach((row, i) => {
      const cell = row.cells[column];
      if (status.test(title)) badge(cell);
      if (enabled('amounts') && title === 'Amount (minor units)' && values[i][titles.indexOf('Currency')] === 'PHP' &&
          /^\d+$/.test(values[i][column])) {
        const display = document.createElement('strong');
        display.className = 'ks-pesos';
        display.textContent = pesos(values[i][column]);
        cell.prepend(display, ' ');
      }
      if (monetary.test(title)) cell.classList.add('ks-money');
      if (keys[i] === null) cell.classList.add('ks-missing');
    });
    if (!enabled('sorting') || rows.length < 2 || header.children.length) return;
    const control = document.createElement('button');
    control.type = 'button';
    control.className = 'ks-sort';
    control.textContent = title;
    control.title = 'Sort by ' + title + ' · ascending, descending, original order';
    header.replaceChildren(control);
    control.onclick = () => {
      const previous = header.getAttribute('aria-sort');
      const direction = previous === 'ascending' ? 'descending' : previous ? null : 'ascending';
      headers.forEach(h => h.removeAttribute('aria-sort'));
      const order = rows.map((_, i) => i);
      if (direction) {
        header.setAttribute('aria-sort', direction);
        order.sort((i, j) => {
          const a = keys[i], b = keys[j];
          if (a === null || b === null) return Number(a === null) - Number(b === null);
          const comparison = typeof a === 'bigint' && typeof b === 'bigint'
            ? (a < b ? -1 : a > b ? 1 : 0) : collator.compare(String(a), String(b));
          return direction === 'ascending' ? comparison : -comparison;
        });
      }
      body.replaceChildren(...order.map(i => rows[i]));
      note.textContent = direction ? scope + ' · ' + title + ' · ' + direction : original;
    };
  });
}

function summary(table, facts, title) {
  if (!facts.length) return;
  const panel = document.createElement('section');
  panel.className = 'ks-finance';
  panel.setAttribute('aria-label', title);
  const heading = document.createElement('h2');
  heading.textContent = title;
  const list = document.createElement('dl');
  for (const [label, value] of facts) {
    const block = document.createElement('div');
    const term = document.createElement('dt');
    const amount = document.createElement('dd');
    term.textContent = label;
    amount.textContent = value || 'Not recorded';
    if (!value || missing.test(value)) amount.className = 'ks-missing';
    block.append(term, amount);
    list.append(block);
  }
  panel.append(heading, list);
  const anchor = tableBlock(table);
  const strip = anchor.previousElementSibling;
  (strip?.matches('.tiles') ? strip : anchor).before(panel);
  if (anchor.matches('.wide')) {
    const original = document.createElement('details');
    const toggle = document.createElement('summary');
    toggle.textContent = 'Original voucher table';
    anchor.before(original);
    original.append(toggle, anchor);
  }
}

function evidence(article) {
  for (const img of article.querySelectorAll('img.evidence-preview')) {
    const line = img.closest('p');
    const label = line?.previousElementSibling;
    const info = line?.nextElementSibling;
    if (!info?.querySelector('a[href]')) continue;
    const listCard = img.closest('.grid.cards li');
    if (listCard) {
      listCard.classList.add('ks-evidence');
      continue;
    }
    if (!label || !label.matches('h3,p') || label.textContent.trim() !== img.alt) continue;
    const hash = info.nextElementSibling;
    let strip = label.previousElementSibling;
    if (!strip?.matches('.ks-evidence-strip')) {
      strip = document.createElement('div');
      strip.className = 'ks-evidence-strip';
      label.before(strip);
    }
    const card = document.createElement('section');
    card.className = 'ks-evidence';
    strip.append(card);
    card.append(label, line, info);
    if (hash?.textContent.startsWith('SHA-256')) {
      const details = document.createElement('details');
      const toggle = document.createElement('summary');
      toggle.textContent = 'Image checksum';
      details.append(toggle, hash);
      card.append(details);
    }
  }
  for (const figure of article.querySelectorAll('.album .tiles figure')) {
    const img = figure.querySelector('img');
    if (!img) continue;
    figure.classList.add('ks-evidence');
    const title = document.createElement('span');
    title.className = 'ks-kind';
    title.textContent = img.alt || 'Evidence';
    figure.prepend(title);
  }
}

export function journal(article, enabled) {
  if (article.dataset.ksJournal) return;
  if (!article.querySelector('.evidence-preview, .album .wide, .album .tiles figure') &&
      !Array.from(article.querySelectorAll('thead th')).some(h =>
        ['Disbursed','Recorded value','Archive reference','Included total'].includes(h.textContent.trim()))) return;
  article.dataset.ksJournal = 'ready';
  if (enabled('evidence')) evidence(article);
  if (!enabled('amounts') && !enabled('sorting')) return;
  for (const table of article.querySelectorAll('table')) {
    if (!table.tHead || !table.tBodies[0]) continue;
    const titles = Array.from(table.tHead.rows[0].cells, cell => cell.textContent.trim());
    const rows = Array.from(table.tBodies[0].rows);
    if (!enabled('amounts') && (titles[1] === 'Recorded value' || titles[0] === 'Cash instruction')) continue;
    if (titles[1] === 'Recorded value') {
      const fields = new Map(rows.map(row => Array.from(row.cells, cell => cell.textContent.trim())));
      if (titles[0] === 'Detail') {
        const labels = ['Original amount','Requested Amount','Disbursed Amount','Remaining Balance'];
        summary(table, labels.filter(k => fields.has(k)).map(k => [k, fields.get(k)]), 'Claim amounts');
        const state = article.querySelector('h1 + p strong');
        if (state) badge(state);
      } else if (fields.get('Currency') === 'PHP' && /^\d+$/.test(fields.get('Amount Minor'))) {
        summary(table, [['Original amount', pesos(fields.get('Amount Minor'))],
          ['Recorded state', fields.get('State')]], 'Pay Code snapshot');
      }
    } else if (titles[0] === 'Cash instruction' && rows.length === 1) {
      summary(table, Array.from(rows[0].cells, (cell, i) => [titles[i], cell.textContent.trim()]), 'Voucher summary');
    } else if (titles.some(t => monetary.test(t) || t === 'Attempts')) {
      ledger(table, titles, enabled);
    }
  }
}
