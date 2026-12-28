import {financialSummary, financialStats, pesos, sortableList} from './widgets.js';

const input = document.querySelector('.lookup input');
const coverage = document.getElementById('coverage');
const order = document.getElementById('order');
const profiles = [...document.querySelectorAll('details[data-coverage]')];
const sort = sortableList(order, profiles, {
  latest: row => -Number(row.dataset.latest.replace(/[^0-9]/g, '')),
  attempts: row => -row.querySelectorAll('li:not([hidden])').length,
  high: row => {
    const paid = [...row.querySelectorAll('li:not([hidden])[data-minor]:not([data-minor=""])')];
    return paid.length ? paid.reduce((n, item) => n - BigInt(item.dataset.minor), 0n) : null;
  }
});
function matchingRows(group) {
  return [...group.querySelectorAll('li')].filter(row => {
    row.hidden = !window.KeepsakePersonal.matches(row.querySelector('[data-organize]').dataset.organize);
    return !row.hidden;
  });
}

function filter() {
  const rows = [];
  let count = 0, shared = 0;
  for (const profile of profiles) {
    const attempts = matchingRows(profile);
    profile.hidden = !attempts.length || !profile.dataset.suffix.endsWith(input.value.trim()) ||
      (coverage.value && profile.dataset.coverage !== coverage.value);
    if (!profile.hidden) {
      count++;
      if (profile.dataset.coverage === 'both') shared++;
      rows.push(...attempts);
      profile.dataset.latest = attempts[0].dataset.time;
      const {paid, minor, first, last} = financialStats(attempts);
      const [source, amount] = profile.querySelectorAll('summary span');
      source.querySelector('small').textContent = attempts.length +
        (attempts.length === 1 ? ' attempt' : ' attempts') + ' · ' + paid + ' successful';
      amount.textContent = paid ? pesos(minor) : 'No successful amount';
      if (paid) {
        const dates = document.createElement('small');
        dates.textContent = first + ' to ' + last;
        amount.append(dates);
      }
    }
  }
  const unlinked = document.getElementById('unlinked');
  if (unlinked) {
    const remaining = matchingRows(unlinked).length;
    unlinked.hidden = !remaining || !!input.value.trim() || !!coverage.value;
    unlinked.querySelector('summary').textContent =
      'Without a matched mobile (' + remaining + ') · excluded from totals';
  }
  sort();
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
document.addEventListener('ks-filter', filter);
window.addEventListener('pageshow', filter);
filter();
