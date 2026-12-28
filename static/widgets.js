// Shared by the live library and the read-only archive enhancements.
export function statusBadge(node) {
  const status = node.textContent.trim();
  node.classList.add('ks-state');
  if (/^(success|succeeded|redeemed)$/i.test(status)) node.classList.add('ks-positive');
  else if (/failed|cancelled|rejected|withdrawn/i.test(status)) node.classList.add('ks-negative');
  else if (/pending|prepared|locked/i.test(status)) node.classList.add('ks-pending');
}

export function pesos(minor) {
  const digits = BigInt(minor);
  const absolute = digits < 0n ? -digits : digits;
  return (digits < 0n ? '-' : '') + '₱' + (absolute / 100n).toLocaleString('en-US') +
    '.' + String(absolute % 100n).padStart(2, '0');
}

export function financialStats(rows) {
  let paid = 0, minor = 0n, first = '', last = '';
  for (const {dataset: d} of rows) {
    if (!d.minor) continue;
    minor += BigInt(d.minor);
    paid++;
    if (!first || d.day < first) first = d.day;
    if (!last || d.day > last) last = d.day;
  }
  return {paid, minor, first, last};
}

export function financialSummary(rows, panel) {
  const {paid, minor, first, last} = financialStats(rows);
  panel.querySelector('#paid').textContent = paid;
  panel.querySelector('#total').textContent = paid ? pesos(minor) : '—';
  panel.querySelector('#span').textContent = paid ? first + ' to ' + last : 'No successful disbursements';
}

export function sortableList(control, rows, keys) {
  const parent = rows[0]?.parentNode;
  function sort() {
    if (!parent) return;
    const key = keys[control.value];
    const ordered = rows.slice();
    if (key) ordered.sort((a, b) => {
      const x = key(a), y = key(b);
      if (x == null || y == null) return Number(x == null) - Number(y == null);
      return x < y ? -1 : x > y ? 1 : 0;
    });
    parent.append(...ordered);
  }
  control.addEventListener('change', sort);
  window.addEventListener('pageshow', sort);
  return sort;
}
