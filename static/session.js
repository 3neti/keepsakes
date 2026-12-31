// Cloud-only. The login gateway owns the session and the logout endpoint.
(() => {
  const target = document.querySelector('#ks-account') || document.querySelector('#ks-tools') || document.querySelector('header .bar');
  if (target) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = 'Sign out';
    target.append(button);
    button.onclick = async () => {
      button.disabled = true;
      try {
        const result = await fetch('/auth/logout', {
          method: 'POST', cache: 'no-store', redirect: 'manual'
        });
        if (result.ok || result.type === 'opaqueredirect' || result.status === 401) {
          const check = await fetch('/auth/check', {cache: 'no-store', redirect: 'manual'});
          if ([401, 403].includes(check.status) || check.type === 'opaqueredirect') {
            try { sessionStorage.removeItem('ks-selection'); } catch {}
            document.documentElement.hidden = true;
            location.replace('/');
            return;
          }
        }
      } catch {
        // Stay on the page and report that sign-out was not confirmed.
      }
      button.disabled = false;
      button.textContent = 'Sign out failed. Retry';
    };
  }

  // Never display a protected document restored from the back/forward cache.
  window.addEventListener('pagehide', () => { document.documentElement.hidden = true; });
  window.addEventListener('pageshow', event => {
    if (event.persisted) location.reload();
  });

  document.addEventListener('visibilitychange', async () => {
    if (document.hidden) {
      document.documentElement.hidden = true;
      return;
    }
    try {
      const response = await fetch('/auth/check', {
        cache: 'no-store', redirect: 'manual', signal: AbortSignal.timeout(8000)
      });
      if (response.status === 204 && !document.hidden) {
        document.documentElement.hidden = false;
        return;
      }
    } catch {
      // Let the gateway handle an unavailable or expired session.
    }
    if (!document.hidden) location.reload();
  });
})();

// Do not extend the library timeout just because a tab is open.
(async () => {
  if (location.pathname.startsWith('/manual/')) return;
  const check = () => fetch('/auth/check', {cache:'no-store', redirect:'manual', signal:AbortSignal.timeout(8000)});
  const conceal = () => {
    document.documentElement.hidden = true;
    try { sessionStorage.removeItem('ks-selection'); } catch {}
    location.replace('/auth/unlock');
  };
  let initial;
  try { initial = await check(); } catch { return; }
  if (initial.status === 423) return conceal();
  if (!initial.headers.has('X-Library-Lock')) return;
  const target = document.querySelector('#ks-account, #ks-tools, header .bar');
  if (target) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = 'Lock library';
    target.prepend(button);
    button.onclick = async () => {
      try {
        const response = await fetch('/auth/lock', {method:'POST', redirect:'manual', cache:'no-store'});
        if ([204,401,423].includes(response.status)) return conceal();
      } catch {}
      button.textContent = 'Lock failed. Retry';
    };
  }
  setInterval(async () => {
    try { if ((await check()).status === 204) return; } catch {}
    conceal();
  }, 15000);
})();
