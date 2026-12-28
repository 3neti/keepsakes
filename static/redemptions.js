import {financialSummary, sortableList} from './widgets.js';

const byId = id => document.getElementById(id);
const rows = [...document.querySelectorAll('.claims li')];
const controls = ['start','end','source','status','person','evidence'].map(byId);
const sort = sortableList(byId('order'), rows, {
  oldest: row => row.dataset.time,
  high: row => row.dataset.minor ? -BigInt(row.dataset.minor) : null,
  low: row => row.dataset.minor ? BigInt(row.dataset.minor) : null,
  source: row => row.dataset.source,
  status: row => row.dataset.status
});

function update() {
  const [start, end, source, status, person, evidence] = controls.map(el => el.value);
  const reversed = start && end && start > end;
  const visible = [];
  for (const row of rows) {
    const d = row.dataset;
    const match = !evidence || (evidence === 'yes' ? !!d.evidence :
      evidence === 'no' ? !d.evidence : d.evidence.split(' ').includes(evidence));
    row.hidden = !match || !window.KeepsakePersonal.matches(row.querySelector('[data-organize]').dataset.organize) || d.day < start || (end && d.day > end) ||
      (source && d.source !== source) || (status && d.status !== status) ||
      (person === 'linked' ? d.person === 'none' : person && d.person !== person);
    if (!row.hidden) visible.push(row);
  }
  byId('count').textContent = visible.length;
  financialSummary(visible, document.querySelector('.ledger'));
  byId('empty').hidden = visible.length > 0;
  byId('empty').textContent = reversed ? 'Choose an end date on or after the start date.' : 'No matching attempts. Clear filters or try a wider date range.';
}
for (const control of controls) control.addEventListener('input', update);
byId('reset').onclick = () => {
  for (const control of controls) control.value = '';
  byId('order').value = '';
  sort();
  update();
};
document.addEventListener('ks-filter', update);
window.addEventListener('pageshow', update);
update();
