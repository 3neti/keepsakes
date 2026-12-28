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
    if (response.status === 400 && action === 'tag-many') {
      throw Error('Use up to 20 tags per record, including existing tags. Each tag can have up to 40 characters.');
    }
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
    if (!tile) {
      const page = record(url, day);
      if (!page) return [];
      if (node?.dataset.title) page.title = node.dataset.title.slice(0,300);
      return [page];
    }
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

  function bulkSelection() {
    const selected = new Map();
    const shell = document.getElementById('ks-shell');
    const scope = shell?.dataset.trayScope;
    const storageKey = 'ks-selection';
    const start = filters && add(filters,'button','Select records',{type:'button'});
    const bar = document.createElement('div');
    bar.className = 'ks-row ks-bulk';
    (filters || shell).after(bar);
    bar.setAttribute('role','region');
    bar.setAttribute('aria-label','Selection tray');
    add(bar,'strong','Selection tray');
    const summary = add(bar,'span','',{role:'status'});
    const all = add(bar,'button','Select all matching records',{type:'button'});
    all.hidden = !filters;
    const review = add(bar,'button','Review selection');
    const cancel = add(bar,'button','Clear tray');
    const notice = document.createElement('p');
    notice.setAttribute('role','status');
    notice.className = 'ks-bulk-result';
    bar.after(notice);
    let active = false;
    let recordButton, currentPage, coverKey;

    function storeTray() {
      if (!selected.has(coverKey)) coverKey = undefined;
      if (!scope) return;
      try {
        if (!selected.size) sessionStorage.removeItem(storageKey);
        else {
          const pages = [...selected.values()].map(({port,path,title,thumb,view}) =>
            ({port,path,title,thumb,view}));
          sessionStorage.setItem(storageKey,JSON.stringify({scope,pages,coverKey}));
        }
      } catch {
        notice.textContent = 'Tab storage unavailable. Selections may be lost on navigation.';
      }
    }

    function restoreTray() {
      if (!scope) return;
      selected.clear();
      coverKey = undefined;
      try {
        const tray = JSON.parse(sessionStorage.getItem(storageKey) || 'null');
        if (tray && tray.scope === scope && Array.isArray(tray.pages) && tray.pages.length <= 100) {
          for (const item of tray.pages) {
            if (!item || !Number.isInteger(item.port) || typeof item.path !== 'string' ||
                typeof item.title !== 'string' || item.path.length > 1024 || item.title.length > 300) continue;
            const page = record('/view/' + item.port + '/' + item.path);
            if (!page || page.path !== item.path || page.port !== item.port) continue;
            page.title = item.title;
            page.view = item.view;
            if (typeof item.thumb === 'string') page.thumb = item.thumb;
            selected.set(statusKey(page),page);
          }
          if (selected.get(tray.coverKey)?.thumb) coverKey = tray.coverKey;
        } else if (tray) sessionStorage.removeItem(storageKey);
      } catch {
        notice.textContent = 'Tab storage unavailable. Selections may be lost on navigation.';
      }
      active = selected.size > 0;
      sync();
    }

    function remember(page) {
      selected.set(statusKey(page),{...page,view:location.pathname});
    }

    function nodePages(node) {
      const pages = sources(node,node.dataset.organize);
      const description = node.getAttribute('aria-label')?.replace(/^Organize /,'');
      if (description && pages.length === 1) pages[0].title = description.slice(0,300);
      const thumb = node.dataset.thumb || node.closest('article[data-kind]')?.querySelector('.zoom img')?.getAttribute('src');
      for (const page of pages) page.thumb = thumb;
      return pages;
    }

    function* matchingPages() {
      // The timeline renders only the first few matches until Show more.
      if (window.KeepsakePersonal.timelineMatches) {
        for (const item of window.KeepsakePersonal.timelineMatches()) {
          const page = record(item.url);
          if (!page) continue;
          page.title = [item.title,item.date.slice(0,10)].filter(Boolean).join(' · ').slice(0,300) || page.title;
          page.thumb = item.thumb;
          yield page;
        }
        return;
      }
      for (const node of document.querySelectorAll('[data-organize]')) {
        // Selection mode hides the button itself. Closed profiles still count.
        if (!node.parentElement.closest('[hidden]')) yield* nodePages(node);
      }
    }

    all.onclick = () => {
      const matches = new Map();
      for (const page of matchingPages()) matches.set(statusKey(page),page);
      if (!matches.size) {
        summary.textContent = 'No matches. ' + selected.size + ' of 100 selected.';
        return;
      }
      const additions = [...matches].filter(([key]) => !selected.has(key));
      if (selected.size + additions.length > 100) {
        summary.textContent = matches.size + ' matching records. Adding them would exceed 100. ' +
          'Narrow the filters. Selection unchanged (' + selected.size + ').';
        return;
      }
      for (const [,page] of additions) remember(page);
      storeTray();
      sync();
    };

    function sync() {
      bar.hidden = !selected.size && (!filters || !active);
      if (start) start.hidden = active;
      if (recordButton) {
        const included = selected.has(statusKey(currentPage));
        recordButton.textContent = included ? 'Remove from tray' : 'Add to tray';
        recordButton.setAttribute('aria-pressed',String(included));
      }
      cancel.textContent = selected.size ? 'Clear tray' : 'Cancel';
      review.disabled = !selected.size;
      summary.textContent = selected.size + ' of 100 selected';
      for (const node of document.querySelectorAll('[data-organize]')) {
        let pick = node.previousElementSibling;
        if (!pick?.classList.contains('ks-pick')) pick = null;
        if (!active) {
          pick?.remove();
          node.hidden = false;
          continue;
        }
        const pages = nodePages(node);
        const count = pages.filter(page => selected.has(statusKey(page))).length;
        if (!pick) {
          pick = document.createElement('button');
          pick.className = 'ks-organize-btn ks-pick';
          pick.type = 'button';
          node.before(pick);
        }
        node.hidden = true;
        pick.disabled = !pages.length;
        pick.textContent = pages.length > 1 ? 'Choose Pay Codes (' + count + ')' : count ? '✓ Selected' : 'Select';
        pick.setAttribute('aria-label', [pick.textContent, node.getAttribute('aria-label')?.replace(/^Organize /,'') || node.dataset.title ||
          node.closest('article')?.querySelector('h2')?.textContent].filter(Boolean).join(' '));
        pick.setAttribute('aria-pressed', count && count !== pages.length ? 'mixed' : String(!!count));
        pick.onclick = () => {
          if (pages.length === 1) return toggle(pages[0]);
          const {box,body} = window.KeepsakeUI.promptBox('Choose Pay Codes');
          box.querySelector('button').textContent = 'Done';
          body.className = 'ks-row';
          for (const page of pages) {
            const button = add(body,'button',page.title);
            button.setAttribute('aria-pressed',String(selected.has(statusKey(page))));
            button.onclick = () => {
              toggle(page);
              button.setAttribute('aria-pressed',String(selected.has(statusKey(page))));
              box.querySelector('[role=status]').textContent = summary.textContent;
            };
          }
        };
      }
    }

    function toggle(page) {
      const key = statusKey(page);
      if (!selected.delete(key)) {
        if (selected.size >= 100) {
          summary.textContent = 'Limit reached. Review your 100 records first.';
          return;
        }
        remember(page);
      }
      if (!filters) active = selected.size > 0;
      storeTray();
      sync();
    }

    if (start) start.onclick = () => {
      active = true;
      notice.textContent = '';
      sync();
      cancel.focus();
    };
    function finish() {
      selected.clear();
      storeTray();
      active = false;
      sync();
      (start || recordButton)?.focus({preventScroll:true});
    }
    cancel.onclick = finish;
    document.addEventListener('ks-badges', () => { if (active) sync(); });
    bar.hidden = true;
    restoreTray();
    window.addEventListener('pageshow', event => {
      if (event.persisted) restoreTray();
    });

    function preview(row, page, unavailable) {
      const thumb = page.thumb;
      const frame = add(row,'span','No preview',{className:'ks-preview'});
      if (!/^\/view\/\d+\/[\w./-]+\.(?:png|jpe?g|webp)$/i.test(thumb) || thumb.includes('..')) return false;
      frame.textContent = '';
      const zoom = add(frame,'button','',{type:'button'});
      zoom.setAttribute('aria-label','Enlarge ' + page.title);
      const image = add(zoom,'img','',{alt:'',loading:'lazy',draggable:false});
      image.onerror = () => {
        frame.textContent = 'No preview';
        unavailable();
      };
      image.src = thumb;
      zoom.onclick = () => {
        const viewer = add(document.body,'dialog','',{className:'ks-enlarge'});
        viewer.setAttribute('aria-label','Enlarged preview');
        const close = add(viewer,'button','Close',{type:'button',className:'ks-album-btn'});
        close.onclick = () => viewer.close();
        const large = add(viewer,'img','',{alt:page.title});
        const src = thumb.replace(/\/thumbs\/([a-f0-9]{12}\.jpg)$/, '/previews/$1')
          .replace(/(\/stamp-images\/[a-f0-9]{64}\/)preview\.png$/, '$1original.png');
        large.onerror = () => {
          large.onerror = null;
          large.src = thumb;
        };
        large.src = src;
        add(viewer,'p',page.title);
        viewer.onclose = () => viewer.remove();
        viewer.showModal();
      };
      return true;
    }

    review.onclick = () => {
      const {box,body,status} = window.KeepsakeUI.promptBox('Review selection');
      body.className = 'ks-batch';
      box.classList.add('ks-review');
      const count = add(body,'strong','',{role:'status'});
      add(body,'small','Drag the handle or use Earlier and Later. Choose a cover for an album.');
      const list = add(body,'ol');
      const orderStatus = add(body,'span','',{role:'status',className:'ks-order-status'});
      let dragged;
      function updateOrder() {
        const items = [...list.children];
        items.forEach((row,index) => {
          row.querySelector('.ks-position').textContent = String(index+1);
          row.querySelector('.ks-up').disabled = index === 0;
          row.querySelector('.ks-down').disabled = index === items.length - 1;
          const cover = row.querySelector('.ks-cover');
          const pinned = row.dataset.key === coverKey;
          cover.setAttribute('aria-pressed',String(pinned));
          cover.textContent = pinned ? '★ Cover' : 'Set cover';
          row.classList.toggle('ks-pinned',pinned);
        });
      }
      function move(row, target, after) {
        if (!target || row === target || body.inert) return;
        if (after) target.after(row);
        else target.before(row);
        const ordered = [...list.children].map(el => selected.get(el.dataset.key));
        selected.clear();
        for (const page of ordered) selected.set(statusKey(page),page);
        storeTray();
        updateOrder();
        orderStatus.textContent = 'Moved to position ' + ([...list.children].indexOf(row)+1) + ' of ' + selected.size;
        row.scrollIntoView({block:'nearest'});
      }
      const rows = new Map();
      function updateReview() {
        const matches = new Set(Array.from(matchingPages(),statusKey));
        if (currentPage) matches.add(statusKey(currentPage));
        let hidden = 0, other = 0;
        for (const [key,flag] of rows) {
          flag.hidden = matches.has(key);
          if (flag.hidden) continue;
          const elsewhere = selected.get(key).view !== location.pathname;
          flag.textContent = elsewhere ? 'From another view' : 'Hidden by filters';
          if (elsewhere) other++;
          else hidden++;
        }
        count.textContent = selected.size + ' selected · ' + hidden + ' hidden by filters' +
          (other ? ' · ' + other + ' from other views' : '');
      }
      for (const [key,page] of selected) {
        const row = add(list,'li');
        row.dataset.key = key;
        const grip = add(row,'span','⠿',{className:'ks-grip',draggable:true,title:'Drag to reorder'});
        add(grip,'span','',{className:'ks-position'});
        grip.ondragstart = event => {
          dragged = row;
          event.dataTransfer.effectAllowed = 'move';
          event.dataTransfer.setData('text/plain','Move selection');
        };
        grip.ondragend = () => { dragged = null; };
        row.ondragover = event => {
          if (!dragged || dragged === row) return;
          event.preventDefault();
          row.classList.add('ks-target');
        };
        row.ondragleave = () => row.classList.remove('ks-target');
        row.ondrop = event => {
          event.preventDefault();
          row.classList.remove('ks-target');
          if (dragged) move(dragged,row,dragged.compareDocumentPosition(row) & Node.DOCUMENT_POSITION_FOLLOWING);
          dragged = null;
        };
        const available = preview(row,page,() => {
          cover.hidden = true;
          if (coverKey === key) {
            coverKey = undefined;
            storeTray();
            updateOrder();
            orderStatus.textContent = 'Cover unavailable. Choose another preview.';
          }
        });
        const info = add(row,'div');
        add(info,'strong',page.title);
        const collection = document.querySelector('#ks-collections a[href="/view/' + page.port + '/"]');
        add(info,'small',collection?.textContent || 'Archive ' + page.port);
        rows.set(key,add(info,'span','Hidden by filters',{className:'ks-filtered'}));
        const tools = add(info,'div','',{className:'ks-sort-tools'});
        const up = add(tools,'button','Earlier',{type:'button',className:'ks-up'});
        const down = add(tools,'button','Later',{type:'button',className:'ks-down'});
        up.onclick = () => {
          move(row,row.previousElementSibling,false);
          (up.disabled ? down : up).focus();
        };
        down.onclick = () => {
          move(row,row.nextElementSibling,true);
          (down.disabled ? up : down).focus();
        };
        const cover = add(tools,'button','Set cover',{type:'button',className:'ks-cover',hidden:!available});
        cover.onclick = () => {
          coverKey = coverKey === key ? undefined : key;
          storeTray();
          updateOrder();
          if (coverKey && action.value === 'favorite-many') {
            action.value = 'album';
            action.onchange();
          }
          orderStatus.textContent = coverKey ? 'Cover selected for this album.' : 'Cover selection cleared.';
        };
        const remove = add(tools,'button','Remove',{type:'button',className:'ks-remove'});
        remove.setAttribute('aria-label','Remove ' + page.title + ' from selection');
        remove.onclick = () => {
          const next = row.nextElementSibling || row.previousElementSibling;
          selected.delete(key);
          storeTray();
          rows.delete(key);
          row.remove();
          sync();
          if (!selected.size) {
            box.close();
            (filters ? cancel : recordButton)?.focus();
            return;
          }
          updateReview();
          updateOrder();
          next.querySelector('.ks-remove').focus();
        };
      }
      updateOrder();
      updateReview();
      document.addEventListener('ks-badges',updateReview);
      box.addEventListener('close',()=>document.removeEventListener('ks-badges',updateReview));
      add(body,'small','Actions include hidden records. Remove only changes this selection.');
      const payload = () => [...selected.values()].map(({port,path,title}) => ({port,path,title}));
      const action = add(body,'select');
      action.setAttribute('aria-label','Bulk action');
      action.add(new Option('Add to favorites','favorite-many'));
      action.add(new Option('Add tags','tag-many'));
      action.add(new Option('Add to album','album'));
      const tags = add(body,'input','',{placeholder:'Tags separated by commas',hidden:true});
      tags.setAttribute('aria-label','Tags');
      const album = add(body,'select','',{hidden:true});
      album.setAttribute('aria-label','Album');
      album.add(new Option('Create a new album',''));
      const name = add(body,'input','',{hidden:true,placeholder:'New album name',maxLength:80});
      name.setAttribute('aria-label','New album name');
      const hint = add(body,'small','',{hidden:true});
      const apply = add(body,'button','Apply to selection',{className:'ks-album-btn'});
      let albums;
      album.onchange = () => {
        name.hidden = album.hidden || !!album.value;
        hint.hidden = album.hidden;
        hint.textContent = album.value ? 'New pages append in tray order. A selected cover replaces the current cover.' :
          'Pages follow tray order. Without a selected cover, the first available preview is used.';
      };
      action.onchange = async () => {
        tags.hidden = action.value !== 'tag-many';
        album.hidden = action.value !== 'album';
        album.onchange();
        status.textContent = '';
        if (!album.hidden && !albums) {
          apply.disabled = action.disabled = true;
          try {
            albums = await window.KeepsakeAlbums.api('list',payload()[0]);
            for (const item of albums) album.add(new Option(item.name,item.id));
          } catch (error) { status.textContent = error.message; }
          finally { apply.disabled = action.disabled = false; }
        }
      };
      if (coverKey) {
        action.value = 'album';
        action.onchange();
      }
      apply.onclick = async () => {
        const values = tags.value.split(',').map(tag => tag.trim()).filter(Boolean);
        if (!tags.hidden && !values.length) {
          status.textContent = 'Enter one or more tags.';
          return;
        }
        if (!name.hidden && !name.value.trim()) {
          status.textContent = 'Enter an album name or choose an existing album.';
          return;
        }
        const close = box.querySelector(':scope > button');
        const pages = payload();
        body.inert = true;
        close.disabled = apply.disabled = true;
        box.oncancel = event => event.preventDefault();
        status.textContent = 'Saving…';
        try {
          let result;
          if (action.value === 'album') {
            const target = albums?.find(item => item.id === album.value);
            const batch = {pages};
            if (selected.has(coverKey)) {
              batch.cover_index = [...selected.keys()].indexOf(coverKey);
              batch.cover_thumb = selected.get(coverKey).thumb;
            }
            result = target
              ? await window.KeepsakeAlbums.api('add-many',{...batch,album:target.id,version:target.version})
              : await window.KeepsakeAlbums.api('create',{...batch,name:name.value});
          } else {
            result = await api(action.value,{pages,tags:tags.hidden ? [] : values});
            refreshBadges();
          }
          notice.textContent = result.changed + ' of ' + pages.length + ' updated. Existing matches were skipped.';
          if (action.value === 'album' && coverKey) notice.textContent += ' Album cover saved.';
          box.close();
          finish();
        } catch (error) {
          status.textContent = error.message;
          box.oncancel = null;
          body.inert = false;
          close.disabled = apply.disabled = false;
        }
      };
    };

    return (toolbar, title) => {
      const page = record(location.pathname);
      if (!page || !/^(?:(?:commercial|primary)\/)?(?:item|vouchers|redemptions|pay-codes)\/[^/]+\/$/.test(page.path)) return;
      currentPage = {...page,title:title || page.title};
      const photo = page.path.match(/^item\/([a-f0-9]{12})\/$/);
      if (photo) currentPage.thumb = '/view/' + page.port + '/thumbs/' + photo[1] + '.jpg';
      const claim = page.path.match(/redemptions\/(claim-\d+)\/$/);
      if (claim) {
        const image = [...document.querySelectorAll('img.evidence-preview')].find(img =>
          img.src.includes('/' + claim[1] + '/') && img.src.endsWith('-preview.png'));
        if (image && new URL(image.src).origin === location.origin) currentPage.thumb = new URL(image.src).pathname;
      }
      recordButton = add(toolbar,'button','Add to tray',{type:'button'});
      recordButton.onclick = () => toggle(currentPage);
      sync();
    };
  }

  const attachTray = (filters || document.getElementById('ks-shell')) && bulkSelection();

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
    if (attachTray) attachTray(bar, title);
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
