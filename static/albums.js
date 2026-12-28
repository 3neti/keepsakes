(() => {
  const main = document.querySelector('#ks-albums');
  function add(parent, type, text = '', attrs = {}) {
    const node = document.createElement(type);
    node.textContent = text;
    Object.assign(node, attrs);
    parent.append(node);
    return node;
  }

  async function api(action, values = {}) {
    const response = await fetch('/albums', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({action, ...values}), redirect:'error'
    });
    if (response.status === 400 && values.cover_thumb) {
      throw Error('Check the album name and cover. Choose another preview if the cover is unavailable.');
    }
    if (response.status === 409) {
      const info = await response.json();
      throw Error(info.detail === 'Duplicate album' ? 'That album name is already in use.' :
        'The album changed in another tab. Refresh and try again.');
    }
    if (!response.ok) throw Error('Album or page unavailable. Refresh and try again.');
    if (!['list','show'].includes(action)) window.KeepsakePersonal?.refreshBadges();
    return response.json();
  }

  function control(parent, label, callback) {
    const button = add(parent, 'button', label, {type:'button', className:'ks-album-btn'});
    button.onclick = async () => {
      button.disabled = true;
      try { await callback(); }
      catch (error) {
        (button.closest('dialog') || main).querySelector('[role=status]').textContent = error.message;
      } finally { button.disabled = false; }
    };
    return button;
  }

  function promptBox(title) {
    const box = add(document.body,'dialog','',{className:'ks-album-dialog'});
    box.setAttribute('aria-label', title);
    box.onclose = () => box.remove();
    add(box,'h2',title);
    const status = add(box,'p');
    status.setAttribute('role','status');
    const body = add(box,'div');
    control(box,'Cancel',()=>box.close());
    box.showModal();
    return {box, body, status};
  }

  function naming(parent, initial, label, submit) {
    const row = add(parent,'div','',{className:'ks-album-name'});
    const input = add(row,'input','',{placeholder:'Album name',value:initial,maxLength:80,autocomplete:'off'});
    input.setAttribute('aria-label','Album name');
    const go = control(row,label,async () => {
      if (!input.value.trim()) {input.focus(); return;}
      await submit(input.value.trim());
    });
    input.onkeydown = event => {
      if (event.key === 'Enter' && !event.isComposing) {event.preventDefault();go.click();}
    };
    input.focus();
  }

  function button(parent, {port,path,title}) {
    const key = {port,path,title:title.slice(0,300)};
    const trigger = add(parent,'button','+ Album',{type:'button', className:'ks-album-btn'});
    trigger.setAttribute('aria-label','Add to album · ' + title);
    trigger.onclick = async () => {
      const {box,body,status} = promptBox('Add to album');
      status.textContent = title;
      function done(result) {
        body.replaceChildren();
        status.textContent = 'Added to album.';
        add(body,'a','View album →',{href:'/albums#'+result.id});
        box.lastElementChild.textContent = 'Done';
        box.lastElementChild.focus();
      }
      try {
        const albums = await api('list',key);
        const choices = add(body,'div','',{className:'ks-album-choices'});
        for (const album of albums) {
          if (album.included) {
            add(choices,'a',album.name + ' · Added ✓',{href:'/albums#'+album.id});
            continue;
          }
          control(choices,album.name + ' · ' + album.count,
            async () => done(await api('add',{...key,album:album.id,version:album.version})));
        }
        naming(body,'','Create and add',async name => done(await api('create',{...key,name})));
      } catch (error) { status.textContent = error.message; }
    };
  }
  window.KeepsakeAlbums = {button, api};
  function mediaLink(link, item) {
    if (!item.url || !item.thumb) return;
    link.dataset.media = item.large || '';
    link.title = 'Enlarge image with Space · Open record with Enter';
    link.setAttribute('aria-keyshortcuts', 'Space');
  }
  window.KeepsakeUI = {add, promptBox, mediaLink};
  if (!main) return;

  const tools = main.querySelector('#album-tools');
  const grid = main.querySelector('#album-grid');
  const status = main.querySelector('#album-status');
  const heading = main.querySelector('h1');
  let renderId = 0;

  function editName(album) {
    const {box,body} = promptBox(album ? 'Rename album' : 'New album');
    naming(body,album?.name || '',album ? 'Rename' : 'Create',async name => {
      const result = await api(album ? 'rename' : 'create',album ?
        {name,album:album.id,version:album.version} : {name});
      box.close();
      if (album) await render();
      else location.hash = result.id;
    });
  }

  function confirmChange(title, text, label, submit) {
    const {box,body,status} = promptBox(title);
    status.textContent = text;
    control(body,label,async () => {await submit();box.close();});
  }

  function show(album) {
    const key = {album:album.id,version:album.version};
    heading.textContent = album.name;
    status.classList.toggle('ks-empty', !album.items.length);
    status.textContent = album.items.length ? album.items.length + (album.items.length === 1 ? ' page' : ' pages') :
      'Open the Timeline, Saved or an archive page and choose + Album to add a page.';
    let dragged;
    const photos = album.items.filter(item => item.url && item.thumb);
    if (photos.length) {
      const play = control(tools,'Slideshow',async () => {
        const {playAlbum} = await import('./media.js');
        await playAlbum(grid,play);
      });
      play.title = 'Play ' + photos.length + ' previews in album order';
    }
    if (album.pinned) control(tools,'Use automatic cover',async () => {
      await api('auto-cover',key);
      await render();
    });
    control(tools,'Rename',()=>editName(album));
    control(tools,'Delete album',()=>confirmChange('Delete this album?',
      'Only this album and its links will be removed. Original pages, favorites and notes will stay in the library.',
      'Delete album', async () => {await api('delete',key);location.hash = '';}));
    album.items.forEach((item,index) => {
      const card = add(grid,'section');
      const link = add(card,item.url ? 'a' : 'div','',item.url ? {href:item.url} : {});
      window.KeepsakeUI.mediaLink(link, item);
      if (item.thumb && item.url) link.dataset.albumPreview = 'true';
      if (item.thumb) add(link,'img','',{src:item.thumb,loading:'lazy',alt:''});
      add(link,'small',item.collection);
      add(link,'h2',item.title);
      if (item.cover) {
        card.classList.add('ks-album-cover');
        add(link,'span','Album cover',{className:'ks-cover-label'});
      }
      if (!item.url) add(link,'p','Source page unavailable');
      const row = add(card,'div','',{className:'ks-album-actions'});
      if (album.items.length > 1) {
        const grip = add(row,'span','⠿ ' + (index+1),{className:'ks-album-grip',draggable:true,title:'Drag to reorder'});
        grip.ondragstart = event => {
          dragged = item;
          event.dataTransfer.effectAllowed = 'move';
          event.dataTransfer.setData('text/plain','Move album page');
        };
        grip.ondragend = () => { dragged = null; };
        card.ondragover = event => {
          if (!dragged || dragged === item) return;
          event.preventDefault();
          card.classList.add('ks-drop');
        };
        card.ondragleave = () => card.classList.remove('ks-drop');
        card.ondrop = async event => {
          event.preventDefault();
          card.classList.remove('ks-drop');
          const source = dragged;
          dragged = null;
          if (!source || source === item) return;
          try {
            await api('move',{...key,member:source.id,target:item.id});
            await render();
            grid.querySelectorAll('section')[index]?.querySelector('a')?.focus();
          } catch (error) { status.textContent = error.message; }
        };
      }
      if (item.url) {
        if (item.thumb && !item.cover) control(row,'Set cover',async () => {
          await api('set-cover',{...key,member:item.id});
          await render();
          grid.querySelector('.ks-album-cover a')?.focus();
        });
        const [, , port, ...parts] = item.url.split('/');
        window.KeepsakePeople?.button(row, {port:Number(port),path:parts.join('/'),title:item.title});
        window.KeepsakePlaces?.button(row, {port:Number(port),path:parts.join('/'),title:item.title});
        window.KeepsakeStories?.button(row, {port:Number(port),path:parts.join('/'),title:item.title});
      }
      async function change(action) {
        await api(action,{...key,member:item.id});
        await render();
        const target = action === 'remove' ? Math.min(album.items.length-2,index)
          : index + (action === 'earlier' ? -1 : 1);
        grid.querySelectorAll('section')[target]?.querySelector('a')?.focus();
      }
      control(row,'Earlier',()=>change('earlier')).disabled = index === 0;
      control(row,'Later',()=>change('later')).disabled = index === album.items.length-1;
      control(row,'Remove',()=>confirmChange('Remove from album?',item.title + ' will remain in its original archive.',
        'Remove',()=>change('remove')));
    });
  }

  async function render() {
    const request = ++renderId;
    const id = location.hash.slice(1);
    tools.replaceChildren();
    grid.replaceChildren();
    heading.textContent = 'Albums';
    status.textContent = 'Loading…';
    if (id) add(tools,'a','← All albums',{href:'/albums'});
    try {
      const result = id ? await api('show',{album:id}) : await api('list');
      if (request !== renderId) return;
      if (id) {show(result);return;}
      control(tools,'New album',()=>editName());
      status.classList.toggle('ks-empty', !result.length);
      status.textContent = result.length ? 'Open an album to browse or arrange its pages.' :
        'Collect pages from different archives without copying the originals. Start here or choose + Album on the Timeline.';
      for (const album of result) {
        const card = add(grid,'section');
        const link = add(card,'a','',{href:'#'+album.id});
        if (album.thumb) add(link,'img','',{src:album.thumb,loading:'lazy',alt:''});
        add(link,'small',album.count + (album.count === 1 ? ' page' : ' pages'));
        add(link,'h2',album.name);
      }
    } catch (error) { if (request === renderId) status.textContent = error.message; }
  }
  window.addEventListener('hashchange',render);
  render();
})();
