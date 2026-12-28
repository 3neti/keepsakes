// Enhance the original Material pages only when a matching archive index exists.
(() => {
  const config = JSON.parse(document.querySelector('meta[name="ks-presentation"]').content).redemption;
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
    const count = add(filters, 'output');
    count.setAttribute('aria-live', 'polite');
    let selected = '';
    function update() {
      const words = normalize(field.value).split(' ');
      let visible = 0;
      items.forEach((item, i) => {
        item.hidden = Boolean(selected && item.dataset.origin !== selected) ||
          !words.every(word => searchable[i].includes(word));
        if (!item.hidden) visible++;
      });
      for (const extra of extras) extra.hidden = Boolean(field.value || (selected && selected !== extra.dataset.extra));
      for (const b of choices.children) b.setAttribute('aria-pressed', String(b.value === selected));
      count.textContent = !items.length ? 'No recorded items' : visible + ' of ' + items.length +
        (report ? ' reports' : parts[0] === 'redeemers' ? ' source entries' : '');
    }
    for (const [key, label] of Object.entries({'': 'All sources', ...sources})) {
      const button = add(choices, 'button', label);
      button.type = 'button';
      button.value = key;
      button.onclick = () => { selected = key; update(); };
    }
    field.oninput = update;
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
  add(amount, 'span', 'Recorded disbursements');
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
    add(a, 'em', row.status.replaceAll('_',' '));
  }
  add(dash, 'p', 'Figures reflect the archived application records. Disbursements have no independent provider reconciliation.');
  article.append(original);
})();
