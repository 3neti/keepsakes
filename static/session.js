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
