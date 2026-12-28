import {financialSummary, sortableList} from './widgets.js';

const input = document.querySelector('.lookup input');
const coverage = document.getElementById('coverage');
const order = document.getElementById('order');
const profiles = [...document.querySelectorAll('details[data-coverage]')];
const sort = sortableList(order, profiles, {
  latest: row => -Number(row.dataset.latest.replace(/[^0-9]/g, '')),
  attempts: row => -row.querySelectorAll('li').length,
  high: row => {
    const paid = [...row.querySelectorAll('li[data-minor]:not([data-minor=""])')];
    return paid.length ? paid.reduce((n, item) => n - BigInt(item.dataset.minor), 0n) : null;
  }
});
function filter() {
  const rows = [];
  let count = 0, shared = 0;
  for (const profile of profiles) {
    profile.hidden = !profile.dataset.suffix.endsWith(input.value.trim()) ||
      (coverage.value && profile.dataset.coverage !== coverage.value);
    if (!profile.hidden) {
      count++;
      if (profile.dataset.coverage === 'both') shared++;
      rows.push(...profile.querySelectorAll('li'));
    }
  }
  document.getElementById('count').textContent = count;
  document.getElementById('shared').textContent = shared;
  financialSummary(rows, document.querySelector('.ledger'));
  const status = document.querySelector('#profile-count');
  status.classList.toggle('ks-empty', !count);
  status.textContent = count ? count + (count === 1 ? ' number' : ' numbers') :
    'No matching numbers. Clear filters or try fewer digits.';
}
input.oninput = coverage.onchange = filter;
document.getElementById('reset').onclick = () => {
  input.value = coverage.value = order.value = '';
  sort();
  filter();
};
window.addEventListener('pageshow', filter);
filter();
