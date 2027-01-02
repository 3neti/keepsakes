(() => {
  const $ = selector => document.querySelector(selector);
  const open = $('#pm-open'), dialog = $('#pm-add'), drop = $('#pm-drop');
  const start = $('#pm-start'), cancel = $('#pm-cancel'), label = $('#pm-label');
  const progress = $('#pm-add progress'), status = $('#pm-status');
  const nav = $('.ks-import-nav') || $('article');
  if (!open || !nav) return;
  if (nav.matches('article')) nav.prepend(open);
  else nav.append(open);
  open.hidden = false;
  let files = [], busy = false, finishing = false, generation = 0, job = null;
  const MiB = 1024 * 1024;
  const say = (text, error = false) => {
    status.textContent = text;
    status.classList.toggle('error', error);
  };
  let refreshOnClose = false;
  function reset() {
    files = [];
    scanning = false;
    ignored = 0;
    dialog.classList.remove('reviewing');
    start.textContent = 'Import photos';
    $('[data-files]').disabled = $('[data-folder]').disabled = $('#pm-selection').inert = false;
    filter.value = 'all';
    label.value = 'Photos · ' + new Date().toLocaleDateString();
    $('#pm-select').hidden = false;
    $('#pm-list').replaceChildren();
    $('#pm-selection').hidden = progress.hidden = start.disabled = true;
    cancel.textContent = 'Cancel';
    say('');
  }
  const history = $('#pm-receipts');
  async function receipts() {
    const run = generation;
    history.hidden = true;
    history.replaceChildren();
    try {
      const batches = await send('receipts');
      if (run !== generation || !dialog.open || !batches.length) return;
      const title = document.createElement('strong');
      title.textContent = 'DigitalOcean backups · ';
      const check = document.createElement('button');
      check.type = 'button';
      check.textContent = 'Refresh status';
      check.onclick = receipts;
      title.append(check);
      history.append(title);
      for (const batch of batches) {
        const group = document.createElement('details'), summary = document.createElement('summary');
        summary.textContent = batch.label + ' · ' + batch.added + ' · ' + batch.items.length;
        const state = batch.backup === 'verified' && batch.verified
          ? 'Recovery verified · ' + new Date(batch.verified).toLocaleString()
          : batch.backup === 'retry' ? 'Backup failed · retry pending' : 'Backup pending';
        summary.textContent += ' · ' + state;
        if (batch.quarantined) summary.textContent += ' · Local archive quarantined';
        group.append(summary);
        group.ontoggle = () => {
          if (!group.open || group.querySelector('div')) return;
          const grid = document.createElement('div');
          for (const [index, id] of batch.items.entries()) {
            const root = '/photo-import/' + batch.batch + '/' + id + '/';
            const link = document.createElement('button'), img = document.createElement('img');
            link.type = 'button';
            link.onclick = () => {
              const prior = group.querySelector('.pm-large');
              if (prior) prior.remove();
              if (prior?.dataset.item === id) return;
              const preview = document.createElement('img');
              preview.className = 'pm-large';
              preview.alt = img.alt;
              preview.dataset.item = id;
              preview.src = root + 'preview.jpg';
              group.append(preview);
              preview.scrollIntoView({block: 'nearest'});
            };
            const category = Array.from(apply.options).find(o => o.value === batch.categories?.[index]);
            img.alt = 'Preview photo ' + (index + 1) + ' · ' + (category?.textContent || 'Photograph');
            link.title = img.alt;
            img.loading = 'lazy';
            img.src = root + 'thumb.jpg';
            link.append(img);
            grid.append(link);
          }
          group.append(grid);
        };
        history.append(group);
      }
      history.hidden = false;
    } catch {
      if (run === generation && dialog.open) {
        history.textContent = 'Local import history unavailable. Check your library lock.';
        history.hidden = false;
      }
    }
  }
  open.onclick = () => { reset(); dialog.showModal(); receipts(); };
  const list = $('#pm-list'), filter = $('#pm-filter'), apply = $('#pm-apply');
  const zoom = $('#pm-view');
  let scanning = false, ignored = 0, zoomRun = 0;
  function sizeText(bytes) {
    if (bytes > 0 && bytes < MiB / 10) return Math.ceil(bytes / 1024) + ' KiB';
    return (bytes / MiB).toFixed(1) + ' MiB';
  }
  const selected = () => files.filter(item => item.chosen && !item.reason);
  function suggest(name) {
    const stem = name.replace(/\.[^.]+$/, '').toLowerCase().replace(/[_().-]+/g, ' ');
    if (/\b(signature|signatures|autograph|signed by)\b/.test(stem)) return 'signatures';
    if (/\b(chat|conversation|imessage|messages|messenger|whatsapp chat)\b/.test(stem)) return 'chats';
    if (/\b(screen ?shot|screen ?capture|snip)\b/.test(stem)) return 'screens';
    if (/^(img|dsc|pxl|photo|image|camera)\s*\d/.test(stem) || /\.(heic|jpe?g)$/i.test(name)) return 'photos';
    return 'review';
  }
  function update() {
    const picked = selected(), bytes = picked.reduce((sum, item) => sum + item.file.size, 0);
    const duplicates = files.filter(item => item.duplicate).length;
    const invalid = files.filter(item => item.invalid).length;
    const large = bytes > 512 * MiB;
    let visible = 0;
    for (const item of files) {
      const show = {all:true, new:!item.reason, chosen:item.chosen, duplicate:item.duplicate,
        review:!item.reason && item.cat === 'review', invalid:item.invalid};
      item.card.hidden = !show[filter.value];
      if (!item.card.hidden) visible++;
      item.checkbox.checked = item.chosen;
      item.menu.value = item.cat;
    }
    $('#pm-empty').hidden = visible > 0;
    apply.disabled = $('#pm-none').disabled = !picked.length;
    $('#pm-all').disabled = !files.some(item => !item.reason && !item.chosen);
    start.disabled = scanning || large || !picked.length;
    start.textContent = picked.length ? 'Import ' + picked.length : 'Import photos';
    say(picked.length + ' selected · ' + sizeText(bytes) + ' · ' +
      duplicates + (duplicates === 1 ? ' duplicate' : ' duplicates') +
      (invalid ? ' · ' + invalid + ' unreadable' : '') +
      (ignored ? ' · ' + ignored + ' unsupported, empty or oversized files skipped' : '') +
      (large ? ' · Reduce the selection to 512 MiB.' : ''), large);
  }
  function display() {
    list.replaceChildren();
    list.inert = false;
    dialog.classList.toggle('reviewing', !!files.length);
    $('#pm-selection').hidden = !files.length;
    for (const item of files) {
      const node = $('#pm-card').content.firstElementChild.cloneNode(true);
      const {file, reason} = item;
      const checkbox = node.querySelector('input'), menu = node.querySelector('select');
      Object.assign(item, {card:node, checkbox, menu});
      node.classList.toggle('locked', !!reason);
      node.querySelector('span').textContent = file.name;
      node.querySelector('span').title = file.name;
      node.querySelector('.pm-badge').textContent = reason || 'New';
      checkbox.disabled = !!reason;
      checkbox.onchange = () => { item.chosen = checkbox.checked; update(); };
      menu.setAttribute('aria-label', 'Category for ' + file.name);
      for (const option of Array.from(apply.options).slice(1)) menu.add(option.cloneNode(true));
      menu.disabled = !!reason;
      menu.hidden = !!reason;
      menu.onchange = () => { item.cat = menu.value; update(); };
      const button = node.querySelector('.pm-zoom');
      button.setAttribute('aria-label', 'Enlarge ' + file.name);
      if (item.thumb) {
        node.querySelector('img').src = item.thumb;
        button.onclick = () => enlarge(item);
      } else {
        button.disabled = true;
        button.textContent = 'No preview';
      }
      list.append(node);
    }
    update();
  }
  filter.onchange = update;
  $('#pm-all').onclick = () => { for (const item of files) item.chosen = !item.reason; update(); };
  $('#pm-none').onclick = () => { for (const item of files) item.chosen = false; update(); };
  apply.onchange = () => {
    if (apply.value) for (const item of selected()) item.cat = apply.value;
    apply.value = '';
    update();
  };
  async function reviewKey() {
    const result = await send('review-key');
    return crypto.subtle.importKey('raw', Uint8Array.from(atob(result.key), c => c.charCodeAt(0)),
      'AES-GCM', false, ['encrypt']);
  }
  async function reviewImage(key, bytes, action) {
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const cipher = await crypto.subtle.encrypt({
      name:'AES-GCM', iv, additionalData:new TextEncoder().encode(action)
    }, key, bytes);
    const response = await fetch('/photo-import/' + action, {
      method:'POST', cache:'no-store', redirect:'error', credentials:'same-origin',
      headers:{'Content-Type':'application/octet-stream'}, body:new Blob([iv,cipher])
    });
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
  }
  zoom.querySelector('button').onclick = () => zoom.close();
  zoom.onclose = () => {
    zoomRun++;
    zoom.querySelector('img').removeAttribute('src');
    zoom.querySelector('span').textContent = '';
  };
  async function enlarge(item) {
    const run = ++zoomRun;
    const caption = zoom.querySelector('span'), image = zoom.querySelector('img');
    image.src = item.thumb;
    caption.textContent = item.file.name;
    zoom.showModal();
    try {
      const key = await reviewKey();
      if (run !== zoomRun) return;
      const result = await reviewImage(key, await item.file.arrayBuffer(), 'preview');
      if (run !== zoomRun) return;
      if (result.sha !== item.sha) throw new Error('changed');
      image.src = 'data:image/jpeg;base64,' + result.jpeg;
    } catch {
      if (run === zoomRun) caption.textContent = 'Full preview unavailable. Check the file and library lock.';
    }
  }
  async function* walk(entry, run) {
    if (run !== generation) return;
    if (entry.isFile) yield await new Promise((ok, fail) => entry.file(ok, fail));
    else if (entry.isDirectory) {
      const reader = entry.createReader();
      while (run === generation) {
        const entries = await new Promise((ok, fail) => reader.readEntries(ok, fail));
        if (!entries.length) break;
        for (const child of entries) yield* walk(child, run);
      }
    }
  }
  async function select(source) {
    if (busy || scanning) return;
    scanning = true;
    const run = ++generation, next = [];
    dialog.scrollTop = 0;
    list.inert = true;
    let skipped = 0, failure = '';
    $('#pm-selection').inert = true;
    $('[data-files]').disabled = $('[data-folder]').disabled = start.disabled = true;
    say('Reading selection…');
    try {
      for await (const f of source) {
        if (run !== generation) return;
        if (!/\.(jpe?g|png|heic|webp)$/i.test(f.name) || !f.size || f.size > 32 * MiB) {
          skipped++;
          continue;
        }
        if (files.length + next.length >= 500) throw new RangeError();
        next.push(f);
      }
      if (run !== generation) return;
      const seen = new Map(files.filter(item => item.sha).map(item => [item.sha, item]));
      const pending = [];
      const key = await reviewKey();
      if (run !== generation) return;
      progress.hidden = !next.length;
      progress.max = next.length || 1;
      progress.value = 0;
      for (const [index, file] of next.entries()) {
        if (run !== generation) return;
        say('Checking ' + (index + 1) + ' of ' + next.length + ' · ' + file.name);
        const item = {file, cat:suggest(file.name), chosen:false};
        try {
          const bytes = await file.arrayBuffer();
          if (run !== generation) return;
          const hash = await crypto.subtle.digest('SHA-256', bytes);
          item.sha = Array.from(new Uint8Array(hash), n => n.toString(16).padStart(2,'0')).join('');
          const prior = seen.get(item.sha);
          if (prior) {
            item.thumb = prior.thumb;
            item.reason = prior.exists ? 'Already in library' : 'Repeated in selection';
            item.duplicate = true;
          } else {
            const result = await reviewImage(key, bytes, 'thumb');
            if (result.sha !== item.sha) throw new Error('changed');
            item.thumb = 'data:image/jpeg;base64,' + result.jpeg;
            item.exists = result.exists;
            if (result.exists) {
              item.reason = 'Already in library';
              item.duplicate = true;
            } else item.chosen = true;
            seen.set(item.sha, item);
          }
        } catch (e) {
          if (e.message !== '422' && e.name !== 'NotReadableError') throw e;
          item.invalid = true;
          item.reason = 'Unreadable picture';
          delete item.sha;
        }
        if (run !== generation) return;
        pending.push(item);
        progress.value = index + 1;
      }
      files.push(...pending);
      ignored += skipped;
      filter.value = 'all';
    } catch (e) {
      failure = e instanceof RangeError ? 'Choose at most 500 pictures at a time.' :
        ['401','423'].includes(e.message) ? 'Unlock your library and try again.' :
        'Could not verify these pictures. Check the selection and try again.';
    } finally {
      if (run === generation) {
        scanning = false;
        progress.hidden = true;
        $('[data-files]').disabled = $('[data-folder]').disabled = $('#pm-selection').inert = false;
        display();
        if (failure) say(failure, true);
      }
    }
  }
  for (const kind of ['files', 'folder']) {
    const input = $('#pm-' + kind);
    $('[data-' + kind + ']').onclick = () => input.click();
    input.onchange = () => { const chosen = Array.from(input.files); input.value = ''; select(chosen); };
  }
  document.addEventListener('dragover', e => {
    if (e.dataTransfer.types.includes('Files')) e.preventDefault();
  });
  document.addEventListener('drop', e => {
    if (dialog.contains(e.target) || !e.dataTransfer.types.includes('Files')) return;
    if (!dialog.open) open.click();
    dialog.ondrop(e);
  });
  dialog.ondragover = e => { e.preventDefault(); if (!busy) drop.classList.add('over'); };
  dialog.ondragleave = e => { if (!dialog.contains(e.relatedTarget)) drop.classList.remove('over'); };
  dialog.ondrop = e => {
    e.preventDefault();
    drop.classList.remove('over');
    if (busy) return;
    if ($('#pm-select').hidden) reset();
    const entries = Array.from(e.dataTransfer.items, i => i.webkitGetAsEntry?.()).filter(Boolean);
    const run = generation + 1;
    if (entries.length) select((async function* () {
      for (const entry of entries) yield* walk(entry, run);
    })());
    else select(Array.from(e.dataTransfer.files));
  };

  async function send(action, body, index) {
    const headers = {'Content-Type': index === undefined ? 'application/json' : 'application/octet-stream'};
    if (job) headers['X-Photo-Upload'] = job.token;
    if (index !== undefined) {
      headers['X-Photo-Index'] = String(index);
      headers['X-Photo-Format'] = 'review-v1';
    }
    const response = await fetch('/photo-import/' + action, {
      method: 'POST', headers, body, cache: 'no-store', redirect: 'error', credentials: 'same-origin'
    });
    if (!response.ok) throw new Error(String(response.status));
    return response.status === 204 ? null : response.json();
  }
  function stop() {
    if (finishing) return;
    generation++;
    if (busy) {
      say('Cancelling and discarding this batch…');
      cancel.disabled = true;
    } else {
      reset();
      history.replaceChildren();
      dialog.close();
      if (refreshOnClose) location.reload();
    }
  }
  dialog.oncancel = e => { e.preventDefault(); stop(); };
  $('#pm-add [data-close]').onclick = cancel.onclick = stop;
  window.addEventListener('pagehide', () => {
    generation++;
    if (job && !finishing) {
      fetch('/photo-import/cancel', {method:'POST', keepalive:true,
        headers:{'X-Photo-Upload':job.token}}).catch(() => {});
    }
  });
  start.onclick = async () => {
    const picked = selected();
    if (busy || scanning || !picked.length || start.disabled) return;
    if (!label.value.trim()) { say('Enter a batch name.', true); label.focus(); return; }
    const run = ++generation;
    busy = true;
    history.hidden = true;
    let activeFile = '';
    start.disabled = $('#pm-select').hidden = true;
    progress.hidden = false;
    progress.max = picked.length;
    progress.value = 0;
    say('Starting private import…');
    try {
      job = await send('start', JSON.stringify({count: picked.length, label: label.value.trim()}));
      const key = await crypto.subtle.importKey('raw', Uint8Array.from(atob(job.key), c => c.charCodeAt(0)),
        'AES-GCM', false, ['encrypt']);
      for (const [i, {file, cat, sha}] of picked.entries()) {
        if (run !== generation) throw new Error('cancel');
        activeFile = file.name;
        say('Processing ' + (i + 1) + ' of ' + picked.length + ' · ' + file.name);
        const iv = crypto.getRandomValues(new Uint8Array(12));
        const encrypted = await crypto.subtle.encrypt({
          name: 'AES-GCM', iv, additionalData: new TextEncoder().encode(i + '/review-v1')
        }, key, await new Blob([sha + '/' + cat + '\n', file]).arrayBuffer());
        if (run !== generation) throw new Error('cancel');
        const result = await send('picture', new Blob([iv, encrypted]), i);
        progress.value = result.processed;
      }
      if (run !== generation) throw new Error('cancel');
      finishing = cancel.disabled = $('#pm-add [data-close]').disabled = true;
      say('Verifying and saving your batch…');
      const result = await send('finish');
      job = null;
      reset();
      $('#pm-select').hidden = true;
      cancel.textContent = 'Done';
      say(result.imported + ' imported on this Mac · ' + result.skipped + ' exact duplicates skipped.');
      if (result.visible) {
        refreshOnClose = true;
        const recent = document.createElement('a');
        recent.textContent = 'View Recently Added →';
        recent.href = location.pathname.match(/^\/view\/\d+\//)[0] + 'photos/?recent=1';
        status.append(' ', recent);
      } else if (result.visible === false) {
        say(result.imported + ' imported on this Mac. Gallery refresh unavailable. Check your local imports.', true);
      }
    } catch (e) {
      let discarded = !job;
      if (job) {
        try { await send('cancel'); discarded = true; } catch {}
      }
      $('#pm-select').hidden = false;
      progress.hidden = true;
      display();
      if (finishing) say('Could not confirm the save. Retry the selection safely. Exact matches are skipped.', true);
      else if (run !== generation) {
        reset();
        say(discarded ? 'Import cancelled. No pictures added.' : 'Import stopped. Unfinished batches expire automatically.');
      } else if (['401','423'].includes(e.message)) say('Unlock your library and try again.', true);
      else if (e.message === '409') say('Another import is active or this one expired. Try again in two minutes.', true);
      else if (e.message === '422' && activeFile) say('Could not import ' + activeFile +
        '. Deselect it and retry. Nothing was saved.', true);
      else say('Import stopped. Check the picture files and try again. No batch was saved.', true);
    } finally {
      job = null;
      receipts();
      finishing = busy = cancel.disabled = $('#pm-add [data-close]').disabled = false;
    }
  };
})();
