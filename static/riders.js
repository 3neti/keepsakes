(() => {
  const root = document.querySelector('.riders');
  const [search, source, design] = root.querySelectorAll('.lookup input,.lookup select');
  const tabs = root.querySelectorAll('nav button');
  const dialog = root.querySelector('dialog');
  const cards = [...root.querySelectorAll('article')].map(node => ({
    node, text: [...node.querySelectorAll('.rider-body > :not(details)')].map(el => el.textContent).join(' ').toLowerCase(),
    uses: [...node.querySelectorAll('.usage')].map(el => ({el, text:el.textContent.toLowerCase()}))
  }));
  let kind = '';
  function filter() {
    let visible = 0;
    const query = search.value.trim().toLowerCase();
    for (const tab of tabs) tab.setAttribute('aria-pressed', tab.dataset.kind === kind);
    for (const {node, text, uses} of cards) {
      node.hidden = !!kind && node.dataset.kind !== kind;
      if (node.hidden) continue;
      let count = 0;
      for (const {el, text: context} of uses) {
        el.hidden = (source.value && el.dataset.label !== source.value) ||
          (design.value && el.dataset.design !== design.value) ||
          !(text.includes(query) || context.includes(query));
        if (!el.hidden) count++;
      }
      node.hidden = count === 0;
      if (count) {
        node.querySelector('summary').textContent = count + (count === 1 ? ' Pay Code' : ' Pay Codes');
        visible++;
      }
    }
    root.querySelector('[role=status]').classList.toggle('ks-empty', !visible);
    root.querySelector('[role=status]').textContent = visible ?
      visible + (visible === 1 ? ' result' : ' results') : 'No matching content. Try clearing filters.';
  }
  for (const el of [search, source, design]) el.oninput = filter;
  for (const tab of tabs) tab.onclick = () => { kind = tab.dataset.kind; filter(); };
  function reset(name = '') {
    search.value = source.value = '';
    design.value = name;
    kind = name ? 'Stamps' : '';
    filter();
  }
  root.querySelector('#clear').onclick = () => reset();
  for (const button of root.querySelectorAll('.evolution button')) {
    button.onclick = () => reset(button.dataset.design);
  }
  for (const button of root.querySelectorAll('.zoom')) button.onclick = () => {
    const image = dialog.querySelector('img');
    image.alt = button.querySelector('img').alt;
    image.src = button.dataset.full;
    dialog.showModal();
  };
  dialog.querySelector('button').onclick = () => dialog.close();
  window.addEventListener('pageshow', filter);
  filter();
})();
