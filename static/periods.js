// Date only aggregates whose recorded amount agrees with the offline index.
(() => {
  const spans = JSON.parse(document.querySelector('meta[name="ks-presentation"]').content).periods;
  const article = document.querySelector('article.md-content__inner');
  const root = location.pathname.match(/^\/view\/\d+\//)?.[0];
  if (!spans || !article || !root) return;
  function key(anchor) {
    if (!anchor || !anchor.pathname.startsWith(root)) return '';
    return anchor.pathname.slice(root.length);
  }
  function annotate(node, span) {
    if (!span || !node) return;
    const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const text = walker.currentNode;
      const match = /₱([\d,]+\.\d{2})/.exec(text.data);
      if (!match || Number(match[1].replace(/[,.]/g, '')) !== span.minor) continue;
      const range = document.createElement('span');
      range.className = 'ks-period';
      range.textContent = ' ' + span.text;
      range.title = 'First and last successful completion dates · Manila time';
      text.splitText(match.index + match[0].length).before(range);
      return;
    }
  }
  function report(container, data) {
    if (!data) return;
    for (const p of container.querySelectorAll('p')) {
      const text = p.textContent.trim();
      if (p.querySelector('meter')) annotate(p, data[text.slice(0,7)]);
      else if (/^(Recorded successful amounts|Total ·|\d+ attempts · \d+ succeeded|\d+ successes ·|\d+ redemptions? · .*successful attempts)/.test(text)) {
        annotate(p, data.total);
      }
    }
    for (const table of container.querySelectorAll('table')) {
      const headers = Array.from(table.querySelectorAll('thead th'), cell => cell.textContent.trim());
      const legacy = headers.indexOf('Successful payouts');
      for (const row of table.querySelectorAll('tbody tr')) {
        const cells = row.cells;
        if (legacy >= 0) {
          const ref = key(row.querySelector('a'));
          annotate(cells[legacy], ref ? data[ref] : data.total);
        } else if (headers.includes('Included amounts')) {
          annotate(cells[headers.indexOf('Included amounts')], data[cells[0].textContent.trim()]);
        } else if (headers.includes('Included total') && cells[0].textContent.trim() === 'succeeded') {
          annotate(cells[headers.indexOf('Included total')], data[cells[1].textContent.trim()]);
        }
      }
    }
  }
  for (const li of article.querySelectorAll('li')) {
    const ref = key(li.querySelector('a'));
    if (!ref.includes('redeemers/')) continue;
    const last = li.lastChild;
    if (last?.nodeType === Node.TEXT_NODE) {
      last.data = last.data.replace(/ · (\d{4}-\d{2}-\d{2} \d{2}:\d{2})$/, ' · Latest attempt $1');
    }
    annotate(li, spans[ref]);
  }
  const sections = article.querySelectorAll('section[data-origin]');
  if (sections.length) {
    for (const section of sections) report(section, spans[section.dataset.origin]);
  } else report(article, spans);
})();
