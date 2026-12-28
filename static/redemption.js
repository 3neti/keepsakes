// Enhance the original Material pages only when a matching archive index exists.
(() => {
  const presentation = JSON.parse(document.querySelector('meta[name="ks-presentation"]').content);
  const config = presentation.redemption;
  const article = document.querySelector('article.md-content__inner');
  const menu = document.querySelector('.md-nav--primary > .md-nav__list');
  const root = location.pathname.match(/^\/view\/\d+\//)?.[0];
  if (!config || !article || !menu || !root) return;
  const {title, paired, summary} = config;
  const parts = location.pathname.slice(root.length).split('/');
  const sources = {primary: 'Primary', commercial: 'Commercial'};
  const source = paired && Object.hasOwn(sources, parts[0]) ? parts.shift() : '';
  const base = root + (source ? source + '/' : '');
  const groups = {
    Transactions: {'pay-codes': 'Pay Codes', redemptions: 'Redemptions', summary: 'Disbursements'},
    People: {redeemers: 'Redeemers', issuers: 'Issuers'},
    Evidence: {selfie: 'Selfies', signature: 'Signatures', location: 'Location maps'},
    Rider: {messages: 'Messages', destinations: 'Destinations', splashes: 'Splashes', stamps: 'Stamps'},
    Archive: {integrity: 'Integrity & omissions'}
  };
  if (config.hasMuseum) groups.Rider['stamp-museum'] = 'Stamp Museum';
  function add(parent, tag, text = '', cls = '') {
    const node = document.createElement(tag);
    node.className = cls;
    node.textContent = text;
    parent.append(node);
    return node;
  }
  function link(parent, label, href, cls) {
    const a = add(parent, 'a', label, cls);
    a.href = href;
    return a;
  }
  function destination(parent, slug, label, cls = '') {
    if (slug === 'stamp-museum') return link(parent, label, root + slug + '/', cls);
    if (!paired || source || config.directories?.includes(slug)) return link(parent, label, base + slug + '/', cls);
    const button = add(parent, 'button', label, cls);
    button.type = 'button';
    button.setAttribute('aria-haspopup', 'dialog');
    button.onclick = () => {
      const dialog = add(document.body, 'dialog', '', 'rx-picker');
      dialog.setAttribute('aria-label', label);
      add(dialog, 'small', 'Choose a source');
      add(dialog, 'h2', label);
      for (const [key, name] of Object.entries(sources)) {
        link(dialog, name + ' →', root + key + '/' + slug + '/');
      }
      add(dialog, 'button', 'Cancel').onclick = () => dialog.close();
      dialog.onclose = () => dialog.remove();
      dialog.showModal();
    };
    return button;
  }
  function tabs(parent) {
    const tabs = add(parent, 'nav', '', 'rx-tabs');
    tabs.setAttribute('aria-label', 'Source overviews');
    for (const [key, name] of Object.entries({'': 'All sources', ...sources})) {
      const tab = link(tabs, name, root + (key ? key + '/' : ''));
      if (source === key) tab.setAttribute('aria-current', 'true');
    }
  }
  document.body.classList.add('rx');
  const brand = document.querySelector('.md-header__topic .md-ellipsis');
  if (brand) brand.textContent = title;
  const logo = document.querySelector('.md-header__button.md-logo');
  if (logo) logo.href = root;
  menu.replaceChildren();
  menu.classList.add('rx-menu');
  const overview = link(add(menu, 'li'), 'Overview', base);
  if (summary) overview.setAttribute('aria-current', 'page');
  if (paired && source) link(add(menu, 'li'), '← All sources', root);
  for (const [name, sections] of Object.entries(groups)) {
    const group = add(menu, 'li');
    add(group, 'strong', name);
    for (const [slug, label] of Object.entries(sections)) {
      const item = destination(group, slug, label);
      if (parts[0] === slug) item.setAttribute('aria-current', 'true');
    }
  }
  function remember(values) {
    history.replaceState({...history.state, rx: values}, '');
  }
  const prior = history.state?.rx || {};
  const riders = config.riders || {};
  function localCode(anchor) {
    if (!anchor || anchor.origin !== location.origin || !anchor.pathname.startsWith(root)) return;
    const key = anchor.pathname.slice(root.length);
    if (Object.hasOwn(riders, key)) return key;
  }
  function originalStamp(parent, code) {
    const data = riders[code];
    if (!data || !/^[a-f0-9]{64}$/.test(data.stampImage)) return false;
    const path = root + 'stamp-images/' + data.stampImage + '/';
    const button = link(parent, '', path + 'original.png', 'rx-art rx-stamp');
    button.dataset.code = root + code + '#stamp';
    const img = add(button, 'img');
    img.alt = (data.design || 'Stamp') + (data.version ? ' · v' + data.version : '') +
      ' · ' + code.split('/').at(-2);
    img.loading = 'lazy';
    img.src = path + 'preview.png';
    return true;
  }
  if (config.museum) {
    document.title = 'Stamp Museum · ' + title;
    article.replaceChildren();
    article.classList.add('rx-directory');
    link(article, '← All stamps', root + 'stamps/');
    add(article, 'h1', 'Stamp Museum');
    const designs = new Map(), unique = new Map();
    const ordered = Object.entries(riders).sort((a, b) => a[1].rendered.localeCompare(b[1].rendered));
    for (const [code, record] of ordered) {
      const {design, version, stampImage} = record;
      if (unique.has(stampImage)) {
        unique.get(stampImage).push(code);
        continue;
      }
      unique.set(stampImage, [code]);
      if (!designs.has(design)) designs.set(design, new Map());
      const versions = designs.get(design);
      if (!versions.has(version)) versions.set(version, []);
      versions.get(version).push(code);
    }
    const date = code => riders[code].rendered.slice(0, 10);
    const range = codes => date(codes[0]) === date(codes.at(-1)) ? date(codes[0]) :
      date(codes[0]) + ' to ' + date(codes.at(-1));
    const total = [...designs.values()].reduce((n, versions) => n + versions.size, 0);
    add(article, 'p', designs.size + ' designs · ' + total + ' versions · ' + unique.size +
      ' unique images. Rendered ' + range(ordered.map(([code]) => code)) + ' (Manila).');
    const picker = add(article, 'select', '', 'rx-museum-picker');
    picker.setAttribute('aria-label', 'Filter by design');
    add(picker, 'option', 'All designs').value = '';
    const grid = add(article, 'div', '', 'rx-museum');
    function exhibit(parent, code) {
      const tile = add(parent, 'div', '', 'rx-exhibit');
      originalStamp(tile, code);
      for (const key of unique.get(riders[code].stampImage)) {
        link(tile, sources[key.split('/')[0]] + ' · ' + key.split('/')[2] + ' · ' + date(key), root + key);
      }
    }
    const sorted = [...designs].sort(([a,x],[b,y]) => y.size - x.size || a.localeCompare(b));
    for (const [name, versions] of sorted) {
      add(picker, 'option', name).value = name;
      const section = add(grid, 'section', '', 'rx-rider');
      section.dataset.name = name;
      add(section, 'h2', name);
      const row = add(section, 'div', '', 'rx-versions');
      for (const [version, codes] of versions) {
        const panel = add(row, 'div');
        add(panel, 'strong', (version == null ? 'Version unknown' : 'Version ' + version) + ' · ' + codes.length +
          (codes.length === 1 ? ' image' : ' images'));
        add(panel, 'small', range(codes));
        exhibit(panel, codes[0]);
        if (codes.length > 1) {
          const more = add(panel, 'details');
          add(more, 'summary', 'More renderings (' + (codes.length - 1) + ')');
          const rest = add(more, 'div', '', 'rx-stamp-grid');
          for (const code of codes.slice(1)) exhibit(rest, code);
          more.ontoggle = () => section.classList.toggle('expanded', !!section.querySelector('details[open]'));
        }
      }
    }
    picker.onchange = () => {
      for (const section of grid.children) section.hidden = !!picker.value && section.dataset.name !== picker.value;
    };
    return;
  }
  function previewImage(parent, digest, cls) {
    if (!/^[a-f0-9]{64}$/.test(digest)) return;
    const img = add(parent, 'img', '', cls);
    img.loading = 'lazy';
    img.alt = '';
    img.src = root + 'rider-previews/' + digest + '.png';
    return img;
  }
  function previewCard(parent, record, code) {
    const data = record.preview;
    if (!data) return add(parent, 'small', 'No saved web preview');
    const card = add(parent, 'div', '', 'rx-web');
    const image = previewImage(card, data.image, 'rx-cover');
    if (image) {
      image.dataset.riderPreview = 'Destinations';
      image.dataset.code = code ? root + code : location.pathname;
      image.alt = data.title + ' · Captured ' + data.date;
    }
    const copy = add(card, 'div');
    const origin = add(copy, 'small');
    previewImage(origin, data.icon, 'rx-icon');
    add(origin, 'span', record.domain);
    add(copy, 'strong', data.title);
    if (data.description) add(copy, 'p', data.description);
    add(copy, 'small', (data.og ? 'Open Graph' : 'Page metadata') + ' · Captured ' + data.date);
    return card;
  }
  if (parts[0] === 'destinations') {
    const note = add(article, 'p', 'These offline previews were collected after export. The original pages may have looked different at redemption.');
    article.querySelector('h1')?.after(note);
    const seen = new Set();
    for (const h of article.querySelectorAll('h2')) {
      const code = localCode(h.querySelector('a'));
      const record = riders[code];
      if (!record?.domain) continue;
      const preview = previewCard(article, record, code);
      h.after(preview);
      if (seen.has(record.stampImage) || !record.stampImage) continue;
      const slot = document.createElement('div');
      add(slot, 'small', 'Associated stamp · ' + record.domain);
      if (originalStamp(slot, code)) {
        seen.add(record.stampImage);
        preview.after(slot);
      }
    }
  }
  if (parts[0] === 'stamps' && config.hasMuseum) {
    article.querySelector('h1')?.after(link(article, 'Compare versions in the Stamp Museum →', root + 'stamp-museum/'));
  }
  function riderCells(row, code, stampIndex) {
    const data = riders[code] || {};
    const ref = code.split('/').at(-2);
    const assets = root + code.split('pay-codes/')[0] + 'assets/';
    const message = add(row, 'td', data.message || '—', 'rx-message');
    if (data.message) message.dir = 'auto';
    function artwork(cell, folder, label) {
      if (!data[folder]) return false;
      const a = link(cell, '', root + code + '#' + label.toLowerCase(), 'rx-art');
      const img = add(a, 'img');
      img.alt = label + ' · ' + ref;
      img.dataset.riderPreview = folder;
      img.loading = 'lazy';
      img.src = assets + folder + '/' + ref + '-preview.png';
      return true;
    }
    const splash = add(row, 'td');
    if (!artwork(splash, 'splashes', 'Splash')) {
      if (data.splashConfigured) link(splash, 'Text only', root + code + '#splash');
      else splash.textContent = '—';
    }
    const destination = add(row, 'td');
    if (data.domain) {
      const tile = link(destination, '', root + code + '#splash', 'rx-domain');
      if (data.preview) {
        const cover = previewImage(tile, data.preview.image || data.preview.icon, 'rx-cover');
        if (cover && data.preview.image) {
          cover.dataset.riderPreview = 'Destinations';
          cover.alt = data.preview.title + ' · Captured ' + data.preview.date;
        }
        add(tile, 'strong', data.preview.title);
        add(tile, 'small', 'Captured ' + data.preview.date);
      } else add(tile, 'small', 'URL');
      add(tile, 'span', data.domain);
      tile.title = 'View the archived destination on this Pay Code';
    } else destination.textContent = '—';
    const stamp = stampIndex < 0 ? add(row, 'td') : row.cells[stampIndex];
    if (data.design || data.stamps || data.stampImage) {
      stamp.replaceChildren();
      if (originalStamp(stamp, code)) {
        if (data.design) add(stamp, 'small', data.design, 'rx-stamp-name');
      } else if (!artwork(stamp, 'stamps', 'Stamp')) {
        const tile = link(stamp, '', root + code + '#stamp', 'rx-design');
        add(tile, 'small', data.version ? 'Design · v' + data.version : 'Design');
        add(tile, 'span', data.design);
        tile.title = 'Recorded design only. Original stamp image unavailable.';
      }
    } else if (stampIndex < 0) stamp.textContent = '—';
  }
  function enrich(table) {
    const head = table.tHead?.rows[0];
    if (!head || !table.tBodies.length) return;
    const labels = Array.from(head.cells, cell => cell.textContent.trim());
    const column = labels.findIndex(name => ['Code','Pay Code','Archive reference'].includes(name));
    if (column < 0) return;
    const rows = Array.from(table.tBodies[0].rows);
    const codes = rows.map(row => localCode(row.cells[column]?.querySelector('a')));
    if (!codes.some(Boolean)) return;
    const stamp = labels.indexOf('Stamp');
    for (const name of ['Rider message','Splash','URL', ...(stamp < 0 ? ['Stamp'] : [])]) {
      add(head, 'th', name).scope = 'col';
      labels.push(name);
    }
    table.dataset.rxRiders = '';
    // The heading already identifies this redeemer on every row.
    const self = labels.indexOf('Redeemer');
    if (parts[0] === 'redeemers' && parts[1]?.startsWith('redeemer-') && self >= 0) {
      head.cells[self].hidden = true;
      for (const row of rows) row.cells[self].hidden = true;
    }
    const caption = table.createCaption();
    caption.textContent = 'Rider settings at export · Select images to enlarge them or titles to open archived details. A dash means no record.';
    rows.forEach((row, i) => {
      riderCells(row, codes[i] || '', stamp);
      for (const cell of row.cells) cell.dataset.label = labels[cell.cellIndex];
      const attempt = row.cells[labels.indexOf('Attempt')]?.querySelector('a');
      const anchor = attempt && document.getElementById(attempt.textContent.trim());
      if (anchor?.matches('h2') && anchor.nextElementSibling?.matches('p') &&
          anchor.nextElementSibling.querySelector('img')) {
        link(attempt.parentElement, 'View evidence ↓', '#' + anchor.id, 'rx-jump');
      }
    });
  }
  if (Object.keys(riders).length) {
    for (const table of article.querySelectorAll('table')) enrich(table);
  }
  if (parts[0] === 'stamps' && paired) {
    const seen = new Set();
    const grid = article.querySelector('.rx-rider') && add(article, 'div', '', 'rx-stamp-grid');
    for (const h of article.querySelectorAll('h2')) {
      const code = localCode(h.querySelector('a'));
      if (!code) continue;
      const row = h.closest('.rx-rider');
      if (grid && row) grid.append(row);
      const digest = riders[code].stampImage;
      const note = h.nextElementSibling?.nextElementSibling;
      if (!digest) {
        if (note?.textContent.includes('not requested')) note.textContent = 'Original image unavailable';
        continue;
      }
      if (seen.has(digest)) {
        if (note) note.textContent = 'Shared stamp · see Pay Code';
        continue;
      }
      seen.add(digest);
      const slot = document.createElement('div');
      if (originalStamp(slot, code)) {
        h.after(slot);
        if (row) row.dataset.design = (riders[code].design || 'Unspecified') +
          (riders[code].version ? ' · v' + riders[code].version : '');
        if (note?.textContent.includes('not requested')) note.remove();
      }
    }
    if (grid && seen.size) {
      const intro = document.createElement('p');
      intro.className = 'rx-stamp-count';
      intro.textContent = seen.size + ' distinct original stamps · Select a thumbnail to enlarge it. Other entries have design details only.';
      grid.before(intro);
    }
  }
  const detail = /^(claim|pay-code|redeemer)-[0-9]+$/.test(parts[1] || '');
  if (detail) {
    document.body.classList.add('rx-detail');
    if (['pay-codes','redemptions'].includes(parts[0])) {
      const code = parts[0] === 'pay-codes' ? location.pathname.slice(root.length).replace(/index[.]html$/, '') :
        localCode(article.querySelector('a[href*="/pay-codes/"]'));
      const record = riders[code];
      const label = [...article.querySelectorAll('p > strong')].find(el => el.textContent.trim() === 'Destination');
      if (record?.preview && label?.parentElement.nextElementSibling) {
        label.parentElement.nextElementSibling.after(previewCard(article, record, code));
      }
    }
    const stampHeading = article.querySelector('#stamp');
    if (stampHeading) {
      const code = parts[0] === 'pay-codes' ? source + '/' + parts.slice(0,2).join('/') + '/' :
        localCode(article.querySelector('a[href*="/pay-codes/"]'));
      const slot = document.createElement('div');
      if (originalStamp(slot, code)) {
        const old = stampHeading.nextElementSibling;
        if (old?.textContent.includes('not requested')) old.remove();
        stampHeading.after(slot);
      }
    }
    const nav = document.createElement('nav');
    nav.className = 'rx-record-links';
    nav.setAttribute('aria-label', 'Related records');
    const heading = article.querySelector('h1');
    heading.after(nav);
    for (const [slug, name] of [['redeemers','Redeemer'],['pay-codes','Pay Code']]) {
      const related = article.querySelector('a[href*="/' + slug + '/"]');
      if (parts[0] === 'redemptions' && related && related.origin === location.origin && related.pathname.startsWith(base)) {
        link(nav, name, related.href);
      }
    }
    for (const [id, name] of [['redemption-timeline','Attempts'],['evidence','Evidence'],
                              ['claim-evidence','Evidence'],['rider-experience','Rider'],['stamp','Stamp']]) {
      if (article.querySelector('#' + id)) link(nav, name, '#' + id);
    }
    if (parts[0] === 'redeemers') {
      const first = article.querySelector('.rx-jump');
      if (first) link(nav, 'Evidence', first.hash);
    }
    if (!nav.childElementCount) nav.remove();
  }
  // Restore the native MkDocs filters only after history.js has created its inputs.
  if (article.querySelector('#filters')) window.addEventListener('load', () => {
    const inputs = Array.from(article.querySelectorAll('#filters input'));
    inputs.forEach((input, i) => {
      if (typeof prior.fields?.[i] === 'string') input.value = prior.fields[i];
      input.addEventListener('input', () => remember({fields: inputs.map(x => x.value)}));
    });
    if (prior.fields) inputs[0]?.dispatchEvent(new Event('input'));
  });
  const filters = article.querySelector('#rx-filter');
  if (filters) {
    document.body.classList.add('rx-directory');
    const items = [...article.querySelectorAll('[data-origin]')];
    const extras = [...article.querySelectorAll('[data-extra]')];
    const report = ['integrity', 'summary'].includes(parts[0]);
    const normalize = text => text.toLowerCase().replace(/[,₱]/g, '').replace(/\s+/g, ' ').trim();
    const searchable = items.map(item => normalize(item.textContent));
    const choices = add(filters, 'div', '', 'rx-tabs');
    choices.setAttribute('role', 'group');
    choices.setAttribute('aria-label', 'Filter by source');
    const field = add(filters, 'input');
    field.type = 'search';
    field.placeholder = 'Search this section';
    field.setAttribute('aria-label', field.placeholder);
    field.hidden = report || !items.length;
    field.autocomplete = 'off';
    field.spellcheck = false;
    let design;
    if (parts[0] === 'stamps' && items.some(item => item.dataset.design)) {
      design = add(filters, 'select');
      design.setAttribute('aria-label', 'Stamp design and version');
      add(design, 'option', 'All stamp entries').value = '';
      add(design, 'option', 'Original images only').value = 'original';
      add(design, 'option', 'Design details only').value = 'missing';
      const versions = [...new Set(items.map(item => item.dataset.design).filter(Boolean))];
      for (const version of versions.sort((a,b) => a.localeCompare(b, 'en', {numeric:true}))) {
        add(design, 'option', version).value = version;
      }
      if ([...design.options].some(option => option.value === prior.design)) design.value = prior.design;
    }
    filters.classList.add('ks-filters');
    const clear = add(filters, 'button', 'Clear filters', 'ks-clear');
    clear.type = 'button';
    clear.onclick = () => {
      selected = field.value = '';
      if (design) design.value = '';
      update();
    };
    const count = add(filters, 'output');
    count.setAttribute('aria-live', 'polite');
    let selected = Object.hasOwn(sources, prior.source) ? prior.source : '';
    if (!field.hidden && typeof prior.query === 'string') field.value = prior.query;
    function update() {
      const words = normalize(field.value).split(' ');
      let visible = 0;
      items.forEach((item, i) => {
        const version = item.dataset.design;
        const mode = design?.value;
        const matches = !mode || (mode === 'original' && version) || (mode === 'missing' && !version) || mode === version;
        item.hidden = !matches || Boolean(selected && item.dataset.origin !== selected) ||
          !words.every(word => searchable[i].includes(word));
        if (!item.hidden) visible++;
      });
      for (const extra of extras) extra.hidden = Boolean(field.value || (selected && selected !== extra.dataset.extra));
      for (const b of choices.children) b.setAttribute('aria-pressed', String(b.value === selected));
      count.classList.toggle('ks-empty', !visible);
      count.textContent = items.length && !visible ? 'No matches. Clear filters to see all records.' : !items.length ? 'No recorded items' : visible + ' of ' + items.length +
        (report ? ' reports' : parts[0] === 'redeemers' ? ' source entries' : '');
    }
    for (const [key, label] of Object.entries({'': 'All sources', ...sources})) {
      const button = add(choices, 'button', label);
      button.type = 'button';
      button.value = key;
      button.onclick = () => { selected = key; update(); };
    }
    function saveFilters() {
      remember({source:selected, query:field.value, design:design?.value});
    }
    if (design) design.onchange = () => { update(); saveFilters(); };
    filters.addEventListener('click', event => {
      if (event.target.closest('button')) saveFilters();
    });
    field.oninput = () => { update(); saveFilters(); };
    update();
  }
  if (!summary) {
    const crumb = document.createElement('div');
    crumb.className = 'rx-crumb';
    link(crumb, title, root);
    if (source) link(crumb, ' / ' + sources[source], base);
    if (source && config.directories?.includes(parts[0])) {
      const label = Object.values(groups).find(group => Object.hasOwn(group, parts[0]))[parts[0]];
      link(crumb, 'All ' + label + ' →', root + parts[0] + '/', 'rx-back');
    }
    article.prepend(crumb);
    return;
  }
  document.body.classList.add('rx-overview');
  const original = document.createElement('details');
  original.className = 'rx-original';
  add(original, 'summary', 'Original archive overview');
  original.append(...article.childNodes);
  const dash = add(article, 'div', '', 'rx-dashboard');
  const hero = add(dash, 'section', '', 'rx-hero');
  add(hero, 'small', 'Redemption archive');
  add(hero, 'h1', title);
  if (paired) tabs(hero);
  const stats = add(hero, 'div', '', 'rx-stats');
  for (const [key, name] of Object.entries({codes:'Pay Codes', claims:'Attempts', succeeded:'Successful', mobiles:'Distinct mobiles'})) {
    const stat = add(stats, 'div');
    add(stat, 'strong', String(summary[key]));
    add(stat, 'span', name);
  }
  const amount = add(hero, 'div', '', 'rx-total');
  add(amount, 'strong', (summary.minor / 100).toLocaleString('en-PH', {style:'currency', currency:'PHP'}));
  const period = presentation.periods?.total;
  const dates = period && period.minor === summary.minor ? ' ' + period.text : ' · Date range unavailable';
  add(amount, 'span', 'Recorded disbursements' + dates);
  add(dash, 'h2', 'Redemption evidence');
  const evidence = add(dash, 'div', '', 'rx-evidence');
  for (const [slug, label] of Object.entries(groups.Evidence)) {
    const card = destination(evidence, slug, '', 'rx-tile');
    add(card, 'strong', String(summary[slug]));
    add(card, 'span', label + ' ↗');
  }
  add(dash, 'h2', 'Explore');
  const grid = add(dash, 'div', '', 'rx-explore');
  for (const [group, sections] of Object.entries(groups)) {
    if (group === 'Evidence') continue;
    for (const [slug, name] of Object.entries(sections)) destination(grid, slug, name);
  }
  if (summary.recent.length) add(dash, 'h2', 'Recent attempts');
  for (const row of summary.recent) {
    if (!row.url.startsWith(root)) continue;
    const a = link(dash, '', row.url, 'rx-event');
    if (row.thumb.startsWith(root)) {
      const img = add(a, 'img');
      img.alt = '';
      img.loading = 'lazy';
      img.src = row.thumb;
    }
    const info = add(a, 'span');
    add(info, 'strong', row.title);
    add(info, 'span', row.date.slice(0,16).replace('T',' ') + ' · Manila');
    add(a, 'em', row.status.replaceAll('_',' ')).dataset.badge = '';
  }
  add(dash, 'p', 'Figures reflect the archived application records. Disbursements have no independent provider reconciliation.');
  article.append(original);
})();
