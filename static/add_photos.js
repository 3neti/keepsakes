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
  function reset() {
    files = [];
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
      title.textContent = 'Local imports · awaiting gallery integration';
      history.append(title);
      for (const batch of batches) {
        const group = document.createElement('details'), summary = document.createElement('summary');
        summary.textContent = batch.label + ' · ' + batch.added + ' · ' + batch.items.length;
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
            img.alt = 'Preview photo ' + (index + 1);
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
  function display(skipped = 0) {
    const bytes = files.reduce((sum, file) => sum + file.size, 0);
    const list = $('#pm-list');
    list.inert = false;
    list.replaceChildren();
    $('#pm-selection').hidden = !files.length;
    for (const [i, file] of files.entries()) {
      const li = document.createElement('li'), name = document.createElement('span');
      name.textContent = file.name;
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.textContent = 'Remove';
      remove.setAttribute('aria-label', 'Remove ' + file.name);
      remove.onclick = () => { files.splice(i, 1); display(); };
      li.append(name, remove);
      list.append(li);
    }
    const large = bytes > 512 * MiB;
    start.disabled = large || !files.length;
    say(files.length + ' selected · ' + (bytes / MiB).toFixed(1) + ' MiB' +
      (skipped ? ' · ' + skipped + ' unsupported, empty or oversized files skipped' : '') +
      (large ? ' · Reduce the selection to 512 MiB.' : ''), large || !files.length);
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
    if (busy) return;
    const run = ++generation, next = [];
    $('#pm-list').inert = true;
    let skipped = 0;
    start.disabled = true;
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
      files.push(...next);
      display(skipped);
    } catch (e) {
      if (run !== generation) return;
      display();
      say(e instanceof RangeError ? 'Choose at most 500 pictures at a time.' :
        'Could not read the selection. Try Choose files or Choose folder.', true);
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
    if (index !== undefined) headers['X-Photo-Index'] = String(index);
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
    if (busy || !files.length) return;
    if (!label.value.trim()) { say('Enter a batch name.', true); label.focus(); return; }
    const run = ++generation;
    busy = true;
    history.hidden = true;
    let activeFile = '';
    start.disabled = $('#pm-select').hidden = true;
    progress.hidden = false;
    progress.max = files.length;
    progress.value = 0;
    say('Starting private import…');
    try {
      job = await send('start', JSON.stringify({count: files.length, label: label.value.trim()}));
      const key = await crypto.subtle.importKey('raw', Uint8Array.from(atob(job.key), c => c.charCodeAt(0)),
        'AES-GCM', false, ['encrypt']);
      for (const [i, file] of files.entries()) {
        if (run !== generation) throw new Error('cancel');
        activeFile = file.name;
        say('Processing ' + (i + 1) + ' of ' + files.length + ' · ' + file.name);
        const iv = crypto.getRandomValues(new Uint8Array(12));
        const encrypted = await crypto.subtle.encrypt({
          name: 'AES-GCM', iv, additionalData: new TextEncoder().encode(String(i))
        }, key, await file.arrayBuffer());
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
        '. Remove it and retry. Nothing was saved.', true);
      else say('Import stopped. Check the picture files and try again. No batch was saved.', true);
    } finally {
      job = null;
      receipts();
      finishing = busy = cancel.disabled = $('#pm-add [data-close]').disabled = false;
    }
  };
})();
