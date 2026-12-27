const search = document.querySelector('input');
const cards = [...document.querySelectorAll('article')];
const empty = document.querySelector('#empty');
function filter() {
  const query = search.value.trim().toLowerCase();
  let matches = 0;
  for (const card of cards) {
    card.hidden = !card.textContent.toLowerCase().includes(query);
    if (!card.hidden) matches++;
  }
  empty.hidden = matches > 0 || !cards.length;
  document.querySelector('#count').textContent = matches + (matches === 1 ? ' collection' : ' collections');
}
search.oninput = filter;
empty.querySelector('button').onclick = () => { search.value = ''; filter(); search.focus(); };
document.addEventListener('keydown', event => {
  if (event.key === '/' && !document.querySelector('dialog[open]') && document.activeElement !== search) {
    event.preventDefault();
    search.focus();
  }
});
document.querySelector('#privacy').onclick = () => document.querySelector('#about').showModal();
for (const button of document.querySelectorAll('[data-dialog]')) {
  button.onclick = () => document.getElementById(button.dataset.dialog).showModal();
}
for (const close of document.querySelectorAll('dialog button')) {
  close.onclick = () => close.closest('dialog').close();
}
