(() => {
  const saved = document.querySelector('#ks-saved');
  function add(parent, type, text, attrs = {}) {
    const el = document.createElement(type);
    el.textContent = text;
    Object.assign(el, attrs);
    parent.append(el);
    return el;
  }

  async function api(action, data = {}) {
    const response = await fetch('/personal', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({...data, action})
    });
    if (!response.ok) throw Error(response.status === 409
      ? 'This page changed in another tab. Refresh before editing.'
      : 'Could not access saved pages. Check the viewer and try again.');
    if (action === 'save') refreshBadges();
    return response.json();
  }

  function editor(item, changed) {
    const dialog = add(document.body, 'dialog', '', {id: 'ks-editor'});
    dialog.onclose = () => dialog.remove();
    add(dialog, 'h2', item.title);
    const favorite = add(add(dialog, 'label', 'Favorite '), 'input', '', {
      type: 'checkbox', checked: item.favorite
    });
    const note = add(add(dialog, 'label', 'Personal note'), 'textarea', '', {
      rows: 6, maxLength: 5000, value: item.note, spellcheck: false
    });
    const tags = add(add(dialog, 'label', 'Tags separated by commas'), 'input', '', {
      type: 'text', value: item.tags.join(', '), autocomplete: 'off', spellcheck: false
    });
    const status = add(dialog, 'p', 'Saved in this library. Clear all fields to remove this entry.');
    status.setAttribute('role', 'status');
    const row = add(dialog, 'div', '', {className: 'ks-row'});
    add(row, 'button', 'Cancel', {onclick: () => dialog.close()});
    const save = add(row, 'button', 'Save changes');
    save.onclick = async () => {
      const values = tags.value.split(',').map(t => t.trim()).filter(Boolean);
      if (values.length > 20 || values.some(t => t.length > 40)) {
        status.textContent = 'Use up to 20 tags of 40 characters each.';
        return;
      }
      save.disabled = true;
      try {
        const result = await update(item, {favorite: favorite.checked, note: note.value, tags: values});
        dialog.close();
        changed(result);
      } catch (error) {
        status.textContent = error.message;
        save.disabled = false;
      }
    };
    dialog.showModal();
  }

  function update({port, path, title, favorite, note, tags, version}, edits) {
    return api('save', {port, path, title, favorite, note, tags, version, ...edits});
  }

  function controls(row, item, changed) {
    const star = add(row, 'button', item.favorite ? '★ Favorited' : '☆ Favorite');
    star.setAttribute('aria-pressed', String(item.favorite));
    const edit = add(row, 'button', item.note || item.tags.length ? 'Edit note & tags' : 'Note & tags');
    edit.onclick = () => editor(item, changed);
    star.onclick = async () => {
      star.disabled = true;
      try {
        changed(await update(item, {favorite: !item.favorite}));
      } catch (error) {
        star.disabled = false;
        star.title = error.message;
        add(row, 'span', error.message);
      }
    };
  }

  function organizers(bar, page) {
    window.KeepsakeAlbums?.button(bar, page);
    window.KeepsakePeople?.button(bar, page);
    window.KeepsakePlaces?.button(bar, page);
    window.KeepsakeStories?.button(bar, page);
  }

  let refreshCurrent;
  function record(value, day) {
    if (!value) return;
    try {
      const url = new URL(value, location.href);
      if (url.origin !== location.origin || url.search || url.username || url.password) return;
      const match = url.pathname.match(/^\/view\/(\d+)\/(.+\/)(?:index.html)?$/);
      if (!match) return;
      const path = decodeURIComponent(match[2]);
      const title = path.slice(0,-1).split('/').join(' · ').slice(0,300);
      return {port:Number(match[1]), path, title, day, href:url.pathname};
    } catch { return; }
  }

  function sources(node, url, day) {
    const tile = node?.closest('article[data-kind]');
    if (!tile) return [record(url, day)].filter(Boolean);
    const pages = new Map();
    for (const use of tile.querySelectorAll('.usage:not([hidden])')) {
      const page = record(use.querySelector('a')?.href);
      if (!page) continue;
      page.title = [use.dataset.label, page.title].filter(Boolean).join(' · ').slice(0,300);
      pages.set(page.port + '/' + page.path, page);
    }
    return [...pages.values()];
  }

  const labels = {favorite:'★ Favorite', annotated:'Saved', album:'Album',
    person:'Person', place:'Place', story:'Story'};
  const statusKey = page => page.port + '/' + page.path;
  let statuses = new Map();
  let revision = 0;
  const filters = document.querySelector('[data-personal-filter]');
  const choice = document.createElement('select');
  choice.id = 'personalization';
  if (filters) {
    const label = document.createElement('label');
    label.textContent = 'Personalization';
    label.append(choice);
    filters.querySelector('button').before(label);
    choice.disabled = true;
    choice.add(new Option('Loading…', ''));
    for (const [key, text] of Object.entries({
      favorite:'Favorites only', noted:'With notes', tagged:'With tags', album:'In an album',
      story:'In a story', person:'Linked to a person', place:'Linked to a place',
      organized:'Organized', unorganized:'Unorganized'
    })) choice.add(new Option(text,key));
    choice.onchange = () => document.dispatchEvent(new Event('ks-filter'));
    filters.querySelector('button').addEventListener('click', () => { choice.value = ''; }, true);
  }

  function matches(url) {
    if (!choice.value) return true;
    const page = record(url);
    if (!page) return false;
    const flags = statuses.get(statusKey(page));
    if (choice.value === 'unorganized') return !flags;
    if (choice.value === 'organized') return !!flags;
    return !!flags?.[choice.value];
  }

  function marks(pages) {
    const matches = pages.map(page => statuses.get(statusKey(page))).filter(Boolean);
    const result = [];
    for (const [flag, label] of Object.entries(labels)) {
      const count = matches.filter(item => item[flag]).length;
      if (count) result.push(pages.length > 1 ? label + ' ' + count + '/' + pages.length : label);
    }
    return result;
  }

  function paintBadges() {
    for (const node of document.querySelectorAll('[data-organize],a.day-item')) {
      const pages = sources(node, node.dataset.organize || node.href);
      const values = marks(pages);
      const memory = node.matches('a.day-item');
      const old = memory ? node.querySelector('.ks-marks') : node.nextElementSibling;
      const existing = old?.classList.contains('ks-marks') ? old : null;
      if (!values.length) {
        existing?.remove();
        continue;
      }
      const group = existing || document.createElement('span');
      group.className = 'ks-marks';
      group.replaceChildren();
      for (const value of values) add(group,'span',value,{className:value.startsWith('★') ? 'ks-star' : ''});
      if (!existing) {
        if (memory) node.querySelector('strong')?.parentElement.append(group);
        else node.after(group);
      }
    }
    document.dispatchEvent(new Event('ks-badges'));
  }

  async function refreshBadges() {
    if (!filters && !document.querySelector('[data-organize],a.day-item,.pswp')) return;
    const request = ++revision;
    const previous = statuses;
    try {
      const rows = await api('badges');
      if (request !== revision) return;
      statuses = new Map(rows.map(row => [statusKey(row),row]));
    } catch {
      if (request !== revision) return;
      statuses = new Map();
      if (filters) {
        const active = choice.value;
        choice.value = '';
        choice.disabled = true;
        choice.options[0].textContent = 'Status unavailable';
        if (active) choice.onchange();
      }
      paintBadges();
      return;
    }
    if (filters) {
      choice.disabled = false;
      choice.options[0].textContent = 'All records';
      if (choice.value && (previous.size !== statuses.size ||
          [...statuses].some(([key,flags]) => flags[choice.value] !== previous.get(key)?.[choice.value] ||
            !previous.has(key)))) choice.onchange();
    }
    paintBadges();
  }

  function organize(pages, done, notesOnly = false) {
    if (!pages.length) return;
    const dialog = add(document.body, 'dialog', '', {className:'ks-organize'});
    dialog.setAttribute('aria-label', 'Organize source record');
    dialog.onclose = () => { dialog.remove(); done?.(); };
    add(dialog, 'button', 'Close', {onclick:() => dialog.close()});
    add(dialog, 'h2', notesOnly ? 'Favorite & notes' : 'Organize');
    add(dialog, 'p', 'Changes apply to the source page and all its images.');
    const select = add(dialog, 'select', '', {hidden:pages.length === 1});
    select.setAttribute('aria-label', 'Source record');
    add(select, 'option', 'Choose a Pay Code', {value:'', disabled:true, selected:true});
    pages.forEach((page,index) => add(select,'option',page.title,{value:String(index)}));
    function labelOptions() {
      pages.forEach((page,index) => {
        select.options[index+1].textContent = [page.title,...marks([page])].join(' · ');
      });
    }
    labelOptions();
    document.addEventListener('ks-badges', labelOptions);
    dialog.addEventListener('close', () => document.removeEventListener('ks-badges', labelOptions));
    const body = add(dialog,'div','');
    async function show(page) {
      const section = document.createElement('div');
      body.replaceChildren(section);
      add(section,'a',page.title,{href:page.href});
      const row = add(section,'div','Loading…',{className:'ks-row'});
      function draw(state) {
        row.replaceChildren();
        controls(row, {...page, ...state}, result => {
          draw(result);
          const current = record(location.href.split('?')[0]);
          if (page.port === current?.port && page.path === current.path) refreshCurrent?.(result);
        });
        if (!notesOnly) organizers(row, {port:page.port,path:page.path,title:page.title,day:page.day});
      }
      try { draw(await api('read',{port:page.port,path:page.path})); }
      catch (error) { row.textContent = error.message; }
    }
    select.onchange = () => show(pages[select.value]);
    if (select.hidden) show(pages[0]);
    dialog.showModal();
  }

  const presentation = document.querySelector('meta[name="ks-presentation"]');
  if (!presentation || JSON.parse(presentation.content).widgets.includes('saved')) {
    window.KeepsakePersonal = {sources, organize, marks, paintBadges, refreshBadges, matches};
    window.addEventListener('pageshow', refreshBadges);
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) refreshBadges();
    });
    document.addEventListener('click', event => {
      const button = event.target.closest('[data-organize]');
      if (button) organize(sources(button, button.dataset.organize, button.dataset.day),
        undefined, button.hasAttribute('data-notes-only'));
    });
  }

  async function collection() {
    const header = document.querySelector('.md-header__inner');
    const shell = document.getElementById('ks-shell');
    if (!shell && header && !header.querySelector('.ks-home')) {
      const home = add(header, 'a', 'Home', {
        href: '/', className: 'ks-home', title: 'Back to My Keepsakes'
      });
      home.setAttribute('aria-label', 'Home — My Keepsakes');
      header.querySelector('.md-header__title')?.after(home);
    }
    const [, , port, ...parts] = location.pathname.split('/');
    const key = {port: Number(port), path: decodeURIComponent(parts.join('/'))};
    const title = (document.querySelector('h1')?.innerText.trim() || document.title).slice(0, 300);
    const bar = document.createElement('div');
    bar.className = 'ks-row';
    bar.id = 'ks-tools';
    (document.querySelector('article.md-content__inner') || document.querySelector('main') || document.body).prepend(bar);
    if (!shell) add(bar, 'a', 'My Keepsakes', {href: '/'});
    const config = document.querySelector('meta[name="ks-presentation"]');
    const display = config && JSON.parse(config.content);
    const sections = Object.entries(display?.sections || {});
    if (sections.length) {
      const menu = add(bar, 'details', '', {className: 'ks-sections'});
      add(menu, 'summary', 'Sections');
      const nav = add(menu, 'nav', '');
      nav.setAttribute('aria-label', 'Collection sections');
      for (const [label, slug] of sections) {
        const url = '/view/' + port + '/' + slug + '/';
        const section = add(nav, 'a', label, {href: url});
        if (location.pathname.startsWith(url)) section.setAttribute('aria-current', 'true');
      }
      menu.onkeydown = event => {
        if (event.key === 'Escape') {
          menu.open = false;
          menu.querySelector('summary').focus();
        }
      };
      document.addEventListener('click', event => {
        if (!menu.contains(event.target)) menu.open = false;
      });
    }
    if (display && !display.widgets.includes('saved')) return;
    organizers(bar, {...key, title});
    if (!shell) add(bar, 'a', 'Saved', {href: '/saved'});
    refreshCurrent = draw;
    const buttons = add(bar, 'div', '', {className: 'ks-row'});
    function draw(state) {
      buttons.replaceChildren();
      controls(buttons, {...key, title, ...state}, draw);
    }
    try {
      draw(await api('read', key));
    } catch (error) {
      buttons.textContent = error.message;
    }
  }

  async function listing() {
    const [query, favorites] = saved.querySelectorAll('input');
    const [collection, tag] = saved.querySelectorAll('select');
    const status = saved.querySelector('[role=status]');
    const results = saved.querySelector('#ks-results');
    let items;
    try {
      items = await api('list');
    } catch (error) {
      status.textContent = error.message;
      return;
    }
    function options(select, values) {
      const previous = select.value;
      select.length = 1;
      for (const value of new Set(values.sort())) add(select, 'option', value, {value});
      if (values.includes(previous)) select.value = previous;
    }
    function refresh() {
      options(collection, items.map(i => i.collection));
      options(tag, items.flatMap(i => i.tags.map(t => t.toLowerCase())));
      draw();
    }
    function draw() {
      results.replaceChildren();
      for (const item of items) {
        const text = [item.title, item.collection, item.note, ...item.tags].join(' ').toLowerCase();
        if ((favorites.checked && !item.favorite) || !text.includes(query.value.trim().toLowerCase())
            || (collection.value && item.collection !== collection.value)
            || (tag.value && !item.tags.some(t => t.toLowerCase() === tag.value))) continue;
        const card = add(results, 'section', '');
        add(card, 'small', item.collection);
        const heading = add(card, 'h2', '');
        if (item.port) add(heading, 'a', item.title, {href: '/view/' + item.port + '/' + item.path});
        else heading.textContent = item.title;
        if (item.note) add(card, 'p', item.note);
        const row = add(card, 'div', '', {className: 'ks-row'});
        for (const label of item.tags) {
          add(row, 'button', '#' + label, {onclick: () => { tag.value = label.toLowerCase(); draw(); }});
        }
        if (item.port) window.KeepsakeAlbums?.button(row, item);
        if (item.port) window.KeepsakePeople?.button(row, item);
        if (item.port) window.KeepsakePlaces?.button(row, item);
        if (item.port) window.KeepsakeStories?.button(row, item);
        if (item.port) controls(row, item, result => {
          items = items.filter(i => i !== item);
          if (result.version) items.unshift(result);
          refresh();
        });
      }
      status.classList.toggle('ks-empty', !results.childElementCount);
      status.textContent = !items.length ? 'Open a collection and choose ☆ Favorite or Note & tags to save a page.'
        : !results.childElementCount ? 'No matching saved pages. Clear filters to see all saved pages.'
        : results.childElementCount + ' of ' + items.length + ' saved';
    }
    saved.querySelector('#reset').onclick = () => {
      query.value = collection.value = tag.value = '';
      favorites.checked = false;
      draw();
    };
    saved.oninput = draw;
    refresh();
  }
  if (saved) listing();
  else if (location.pathname.startsWith('/view/')) collection();
})();
