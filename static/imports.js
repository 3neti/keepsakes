(() => {
  const panel = document.querySelector('.ks-imports');
  if (!panel) return;
  const mode = panel.querySelector('[name=date]');
  const dates = panel.querySelectorAll('input[type=date]');
  function sync() {
    for (const field of dates) field.disabled = mode.value === 'unknown';
  }
  mode.addEventListener('change', sync);
  sync();
  function apply() {
    const params = new URLSearchParams({recent: '1'});
    for (const field of panel.querySelectorAll('select,input')) {
      if (!field.disabled && field.value) params.set(field.name, field.value);
    }
    location.search = params.toString();
  }
  panel.querySelector('button').addEventListener('click', apply);
  panel.addEventListener('keydown', event => {
    if (event.key === 'Enter' && event.target.matches('input')) apply();
  });
})();
