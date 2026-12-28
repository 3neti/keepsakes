(() => {
  const input = document.querySelector('.lookup input');
  const select = document.querySelector('.lookup select');
  function filter() {
    let count = 0;
    for (const row of document.querySelectorAll('details[data-coverage]')) {
      row.hidden = !row.dataset.suffix.endsWith(input.value.trim()) ||
        (select.value && row.dataset.coverage !== select.value);
      if (!row.hidden) count++;
    }
    document.querySelector('.lookup [role=status]').textContent =
      count ? count + (count === 1 ? ' number' : ' numbers') : 'No matching numbers';
  }
  input.oninput = select.onchange = filter;
  window.addEventListener('pageshow', filter);
})();
