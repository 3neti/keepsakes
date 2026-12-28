import {statusBadge} from './widgets.js';
(() => {
  const byId = id => document.getElementById(id);
  const records = JSON.parse(byId('events').textContent);
  const names = 'January February March April May June July August September October November December'.split(' ');
  const year = byId('year'), month = byId('month'), order = byId('order');
  const collection = byId('collection'), estimates = byId('estimated');
  const feed = byId('months'), more = byId('more');
  const pageSize = 36;
  const estimated = item => item.basis === 'File modified';
  const series = [...new Set(records.map(item => item.date.slice(0,4)))];
  for (const y of series) year.add(new Option(y || 'Undated', y || 'undated'));
  names.forEach((name,i) => month.add(new Option(name,String(i+1).padStart(2,'0'))));

  function add(parent, tag, text, className) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text) el.textContent = text;
    parent.append(el);
    return el;
  }

  function entry(list, item) {
    const card = add(list, 'div', '', 'moment-card');
    const link = add(card, 'a', '', 'moment');
    link.href = item.url;
    const actions = add(card, 'div', '', 'moment-actions');
    const page = {
      port:item.port, path:item.url.split('/').slice(3).join('/'),
      title:[item.title, item.date.slice(0,10)].filter(Boolean).join(' · ')
    };
    window.KeepsakeAlbums?.button(actions, page);
    window.KeepsakePeople?.button(actions, page);
    window.KeepsakePlaces?.button(actions, page);
    window.KeepsakeStories?.button(actions, {...page,day:item.date.slice(0,10)});
    const organize = add(actions, 'button', 'Favorite & notes');
    organize.dataset.organize = item.url;
    organize.dataset.title = page.title;
    organize.dataset.thumb = item.thumb || '';
    organize.dataset.day = item.date.slice(0,10);
    organize.dataset.notesOnly = '';
    if (item.thumb) {
      link.dataset.media = item.large || '';
      link.title = 'Enlarge image with Space · Open record with Enter';
      link.setAttribute('aria-keyshortcuts', 'Space');
      const img = add(link, 'img');
      img.loading = 'lazy';
      img.alt = '';
      img.src = item.thumb;
    } else {
      add(link, 'span', item.basis === 'Redeemed' ? 'V' : 'C', 'monogram').ariaHidden = 'true';
    }
    const text = add(link, 'div');
    add(text, 'small', item.collection);
    add(text, 'strong', item.title);
    if (item.status) statusBadge(add(text, 'span', item.status.replaceAll('_',' '), 'claim-state'));
    if (item.date) {
      const day = item.date.slice(8,10) + ' ' + names[Number(item.date.slice(5,7))-1].slice(0,3);
      const clock = item.basis === 'Manual date' ? '' : ' · ' + item.date.slice(11,16);
      add(text, 'time', day + clock).dateTime = item.date;
    }
    add(text, 'span', estimated(item) ? 'Estimated · file modified' : item.basis,
      estimated(item) ? 'basis approx' : 'basis');
  }

  let shown = 0, selected = [], lastMonth, list;
  window.KeepsakePersonal.timelineMatches = () => selected;
  function append(limit) {
    for (const item of selected.slice(shown, limit)) {
      const key = item.date.slice(0,7);
      if (key !== lastMonth) {
        lastMonth = key;
        const section = add(feed, 'section');
        add(section, 'h2', key ? names[Number(key.slice(5))-1] + ' ' + key.slice(0,4) : 'Undated');
        list = add(section, 'div', '', 'moments');
      }
      entry(list, item);
      shown++;
    }
    window.KeepsakePersonal?.paintBadges();
    more.hidden = shown >= selected.length;
    more.textContent = 'Show ' + Math.min(pageSize, selected.length - shown) + ' more';
    byId('time-count').classList.toggle('ks-empty', !selected.length);
    byId('time-count').textContent = selected.length
      ? 'Showing ' + shown + ' of ' + selected.length + (selected.length === 1 ? ' entry' : ' entries')
      : 'No entries match these filters. Try another date or include estimated dates.';
    const state = new URLSearchParams();
    for (const field of [collection,year,month,order]) {
      if (field.selectedIndex > 0) state.set(field.id,field.value);
    }
    if (estimates.checked) state.set('estimated','1');
    if (shown > pageSize) state.set('shown',shown);
    history.replaceState(null, '', location.pathname + (state.size ? '#' + state : ''));
  }

  function refresh(limit = pageSize) {
    month.disabled = year.value === 'undated';
    if (month.disabled) month.value = '';
    const matches = records.filter(item =>
      window.KeepsakePersonal.matches(item.url) &&
      (!collection.value || String(item.port) === collection.value) &&
      (!year.value || (item.date.slice(0,4) || 'undated') === year.value) &&
      (!month.value || item.date.slice(5,7) === month.value));
    byId('estimated-count').textContent = '(' + matches.filter(estimated).length + ')';
    selected = matches.filter(item => estimates.checked || !estimated(item));
    if (order.value === 'asc') {
      selected = selected.filter(item => item.date).reverse().concat(selected.filter(item => !item.date));
    }
    feed.replaceChildren();
    lastMonth = null;
    shown = 0;
    append(limit);
  }

  document.addEventListener('ks-filter', () => refresh(Math.max(pageSize, shown)));
  const params = new URLSearchParams(location.hash.slice(1));
  for (const field of [collection,year,month,order]) {
    if ([...field.options].some(opt => opt.value === params.get(field.id))) field.value = params.get(field.id);
    field.onchange = () => refresh();
  }
  estimates.checked = params.get('estimated') === '1';
  estimates.onchange = () => refresh();
  more.onclick = () => {
    const firstNew = shown;
    append(shown + pageSize);
    feed.querySelectorAll('.moment')[firstNew]?.focus();
  };
  byId('reset').onclick = () => {
    for (const field of [collection,year,month,order]) field.selectedIndex = 0;
    estimates.checked = false;
    refresh();
  };
  refresh(Math.max(pageSize, Number.parseInt(params.get('shown'), 10) || 0));
})();
