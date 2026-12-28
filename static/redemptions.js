(() => {
  const byId = id => document.getElementById(id);
  const rows = [...document.querySelectorAll('.claims li')];
  const controls = document.querySelectorAll('.claims .lookup :is(input,select)');
  const money = new Intl.NumberFormat('en-PH', {style:'currency', currency:'PHP'});
  function update() {
    const [start, end, source, status, person, evidence] = [...controls].map(el => el.value);
    const reversed = start && end && start > end;
    let count = 0, paid = 0, minor = 0, first = '', last = '';
    for (const row of rows) {
      const d = row.dataset;
      const match = !evidence || (evidence === 'yes' ? !!d.evidence :
        evidence === 'no' ? !d.evidence : d.evidence.split(' ').includes(evidence));
      row.hidden = !match || d.day < start || (end && d.day > end) ||
        (source && d.source !== source) || (status && d.status !== status) ||
        (person === 'linked' ? d.person === 'none' : person && d.person !== person);
      if (row.hidden) continue;
      count++;
      if (d.minor !== '') {
        minor += Number(d.minor);
        paid++;
        last ||= d.day;
        first = d.day;
      }
    }
    byId('count').textContent = count;
    byId('paid').textContent = paid;
    byId('total').textContent = paid ? money.format(minor / 100) : '—';
    byId('span').textContent = paid ? first + ' to ' + last : 'No successful disbursements';
    byId('empty').hidden = count > 0;
    byId('empty').textContent = reversed ? 'Choose an end date on or after the start date.' : 'No matching attempts.';
  }
  for (const control of controls) control.addEventListener('input', update);
  byId('reset').onclick = () => {
    for (const control of controls) control.value = '';
    update();
  };
  window.addEventListener('pageshow', update);
  update();
})();
