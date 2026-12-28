(() => {
  const shell = document.getElementById('ks-shell');
  if (!shell) return;
  const badges = document.querySelectorAll('[data-badge]');
  if (badges.length) {
    import('./widgets.js').then(({statusBadge}) => badges.forEach(statusBadge));
  }
  const nav = shell.querySelector('#ks-nav');
  const dock = shell.querySelector('#ks-dock');
  const open = shell.querySelector('#ks-open');
  const mobile = matchMedia('(max-width: 1080px)');
  const buttons = [...nav.querySelectorAll('.ks-group button')];
  function collapse(except) {
    for (const button of buttons) {
      const expanded = button === except;
      button.setAttribute('aria-expanded', String(expanded));
      button.nextElementSibling.hidden = !expanded;
    }
  }
  for (const button of buttons) {
    button.onclick = () => collapse(button.nextElementSibling.hidden ? button : null);
  }
  document.addEventListener('click', e => {
    if (!nav.contains(e.target)) collapse();
  });
  nav.addEventListener('focusout', e => {
    if (e.relatedTarget && !e.target.closest('.ks-group')?.contains(e.relatedTarget)) collapse();
  });
  nav.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    const button = buttons.find(b => !b.nextElementSibling.hidden);
    if (button) {
      e.preventDefault();
      collapse();
      button.focus();
    }
  });

  const drawer = document.createElement('dialog');
  drawer.id = 'ks-drawer';
  drawer.setAttribute('aria-label', 'Library navigation');
  const close = document.createElement('button');
  close.textContent = 'Close ×';
  close.onclick = () => drawer.close();
  drawer.append(close);
  open.onclick = () => {
    shell.append(drawer);
    drawer.append(nav);
    drawer.showModal();
    document.documentElement.classList.add('ks-lock');
  };
  function restoreMenu() {
    collapse();
    dock.append(nav);
    drawer.remove();
    document.documentElement.classList.remove('ks-lock');
    if (mobile.matches) open.focus();
  }
  drawer.onclose = restoreMenu;
  mobile.addEventListener('change', () => { if (drawer.open) drawer.close(); collapse(); });
  window.addEventListener('pagehide', () => {
    if (drawer.open) {
      drawer.close();
      restoreMenu();
    }
    collapse();
  });

  const path = location.pathname.replace(/index[.]html$/, '');
  const crumbs = shell.querySelector('#ks-crumbs');
  const links = [...nav.querySelectorAll('a'), shell.querySelector('.ks-saved')];
  const active = links.filter(a => path === a.pathname ||
    (a.pathname.startsWith('/view/') && path.startsWith(a.pathname)))
    .sort((a,b) => b.pathname.length - a.pathname.length)[0];
  if (active) {
    const exact = active.pathname === path;
    active.setAttribute('aria-current', exact ? 'page' : 'location');
    active.closest('.ks-group')?.classList.add('ks-current');
    crumbs.hidden = false;
    const collection = links.find(a => a.closest('#ks-collections') && path.startsWith(a.pathname));
    if (collection && collection !== active) crumbs.append(collection.cloneNode(true));
    if (!exact) {
      const parent = active.cloneNode(true);
      parent.removeAttribute('aria-current');
      crumbs.append(parent);
    }
    const label = document.createElement('span');
    label.textContent = exact ? active.textContent.trim().replace(/^★\s*/, '') :
      document.querySelector('h1')?.textContent.trim() || document.title;
    label.setAttribute('aria-current', 'page');
    crumbs.append(label);
  }
  function focusSearch() {
    if (location.hash === '#library-search') document.getElementById('library-search')?.focus();
  }
  window.addEventListener('hashchange', focusSearch);
  focusSearch();
})();
