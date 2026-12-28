import {statusBadge} from './widgets.js';

function add(parent, tag, text = '', cls = '') {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = text;
  parent.append(node);
  return node;
}

function fold(node, label) {
  if (!node) return;
  const box = document.createElement('details');
  box.className = 'kr-original';
  node.before(box);
  add(box, 'summary', label);
  box.append(node);
  return box;
}

function groupRider(article, heading) {
  const grid = document.createElement('div');
  grid.className = 'kr-rider';
  const parts = [...article.children];
  const start = parts.indexOf(heading);
  let panel;
  for (const node of parts.slice(start + 1)) {
    if (node.matches('h2')) break;
    if (node.matches('h3')) {
      panel = add(grid, 'section');
    } else if (node.matches('p') && node.firstElementChild?.matches('strong') &&
        ['Destination','Redirect','Message','Splash content'].includes(node.textContent.trim())) {
      panel = add(grid, 'section');
    }
    if (!panel) continue;
    const raw = panel.lastElementChild?.textContent.trim() === 'Splash content';
    panel.append(node);
    if (raw && node.matches('p')) fold(node, 'Archived splash text');
    if (node.matches('table,.md-typeset__scrollwrap')) fold(node, 'Stamp settings');
    if (node.matches('p') && /^(Recorded stamp SHA-256|SHA-256)/.test(node.textContent)) fold(node, 'Artwork checksum');
  }
  if (grid.childElementCount) {
    const intro = heading.nextElementSibling;
    (intro?.matches('p') ? intro : heading).after(grid);
  }
}

export function recordDetail(article, context, root) {
  const legacy = context.legacy;
  const body = legacy ? article.querySelector('.album') : article;
  const title = article.querySelector('h1');
  const table = body?.querySelector('table');
  if (!title || !table || article.classList.contains('kr-record')) return;
  const first = table.querySelector('th')?.textContent.trim();
  if (first !== (legacy ? 'Cash instruction' : 'Detail')) return;
  const prefix = location.pathname.slice(root.length).match(/^(primary|commercial)\//)?.[1];
  const base = root + (prefix ? prefix + '/' : '');
  const isLocal = a => a && a.origin === location.origin && a.pathname.startsWith(base);
  const find = slug => [...body.querySelectorAll('p a[href]')].find(a => isLocal(a) && a.pathname.startsWith(base+slug+'/'));
  const profile = find(legacy ? 'people' : 'redeemers');
  const code = legacy ? null : find('pay-codes');
  const issuer = legacy ? null : find('issuers');
  const facts = new Map([...table.querySelectorAll('tbody tr')].map(row => [...row.cells].map(c => c.textContent.trim())));
  const summary = body.querySelector('.ks-finance');
  const intro = legacy ? null : code?.closest('p');
  const state = intro?.querySelector('strong')?.textContent.trim();
  const evidence = legacy ? body.querySelector('.tiles') : body.querySelector('#evidence');
  const rider = legacy ? null : body.querySelector('#rider-experience');
  const archived = legacy ? body.querySelector('p:nth-of-type(2)') : null;
  const count = legacy ? evidence?.querySelectorAll('figure img').length || 0 :
    body.querySelectorAll('img.evidence-preview[src*="/claim-"]').length;
  article.classList.add('kr-record');
  const hero = document.createElement('section');
  hero.className = 'kr-hero';
  title.after(hero);
  const source = context.title + (prefix ? ' · ' + (prefix === 'primary' ? 'Primary' : 'Commercial') : '');
  add(hero, 'small', source, 'kr-kicker');
  const event = add(hero, 'div', '', 'kr-event');
  const status = legacy ? (context.date || profile ? 'Redemption recorded' :
    body.textContent.includes('No redemption recorded') ? 'No redemption recorded' : 'Status unavailable') :
    (state || 'Status unavailable').replaceAll('_',' ');
  statusBadge(add(event, 'span', status));
  if (context.date) add(event, 'strong', context.basis + ' · ' + context.date.slice(0,16).replace('T',' ') + ' Manila');
  const cards = add(hero, 'div', '', 'kr-cards');
  function card(label, value, anchor) {
    const slot = add(cards, anchor ? 'a' : 'div');
    if (anchor) slot.href = anchor.href;
    add(slot, 'small', label + (anchor ? ' ↗' : ''));
    add(slot, 'strong', value);
  }
  if (legacy) {
    for (const link of body.querySelectorAll('a[href*="/people/"]')) {
      link.textContent = link.textContent.replace(/\b(\d{4})\d{3}(\d{4})\b/g, '$1•••$2');
    }
  }
  const contact = profile?.textContent.trim();
  if (!legacy || profile) card('Redeemer', contact?.match(/^[0-9]{4}•••[0-9]{4}$/) ? contact :
    profile ? 'Archived profile' : 'Unavailable', profile);
  if (!legacy) {
    card('Issuer', facts.get('Issuer') || 'Unavailable', issuer);
    card('Pay Code', code?.textContent.trim() || 'Unavailable', code);
  } else {
    card('Payout attempts', String(body.querySelectorAll('table')[1]?.tBodies[0]?.rows.length || 0));
  }
  card('Evidence', count + (count === 1 ? ' image' : ' images'));
  const jumps = add(hero, 'nav', '', 'kr-links');
  jumps.setAttribute('aria-label','Record sections');
  function jump(node, id, label) {
    if (!node) return;
    if (!node.id) node.id = id;
    add(jumps, 'a', label).href = '#' + node.id;
  }
  if (summary) {
    hero.after(summary);
    jump(summary,'record-amounts','Amounts');
    if (!legacy && state !== 'succeeded') {
      add(summary, 'p', 'This attempt is excluded from successful disbursement totals.', 'kr-note');
    }
  }
  if (!legacy) {
    article.querySelector('.rx-record-links')?.remove();
    if (intro && summary) {
      const original = fold(table.closest('.md-typeset__scrollwrap') || table,'Original claim details and timestamps');
      original.append(intro);
      if (issuer?.closest('p')) original.append(issuer.closest('p'));
    }
    jump(evidence,'evidence','Evidence');
    if (rider) {
      groupRider(body, rider);
      jump(rider,'rider-experience','Rider');
    }
  } else {
    if (profile && archived?.contains(profile)) fold(archived,'Archived redemption line');
    if (evidence) {
      const label = document.createElement('h2');
      label.textContent = 'Evidence';
      evidence.before(label);
      jump(label,'evidence','Evidence');
    }
    if (profile && !evidence) {
      const note = document.createElement('p');
      note.className = 'kr-note';
      note.textContent = 'No images are linked to this voucher in the archive.';
      (summary || hero).after(note);
    }
    let riderLink = false;
    for (const h of body.querySelectorAll('h2')) {
      const text = h.textContent.trim();
      if (text === 'Payout attempts') jump(h,'record-attempts','Payout attempts');
      if (['Rider message','Destination · text only','Splash'].includes(text)) {
        h.nextElementSibling?.classList.add('kr-content');
        if (!riderLink) jump(h,'record-rider','Rider');
        riderLink = true;
      }
    }
  }
  if (context.related.length && profile?.pathname === root + context.profile) {
    const section = add(body, 'section', '', 'kr-related');
    const heading = add(section, 'h2', 'Related redemptions');
    jump(heading,'related-redemptions','Related');
    add(section,'p','Closest in time under the same archived mobile profile. A number may be shared or reassigned.');
    for (const row of context.related) {
      const link = add(section,'a','','kr-peer');
      link.href = root + row.path;
      add(link,'strong',row.path.split('/').at(-2) + ' ↗');
      add(link,'span',row.date.slice(0,16).replace('T',' ') + ' Manila');
      if (row.status) statusBadge(add(link,'span',row.status.replaceAll('_',' ')));
    }
    add(section,'a','All records for this mobile ↗').href = profile.href;
  }
  const provenance = add(body, 'section', '', 'kr-source');
  const heading = add(provenance, 'h2', 'Source and integrity');
  jump(heading,'record-source','Source');
  add(provenance,'strong',source);
  add(provenance,'p',legacy ?
    'This voucher comes from the one-time Redeem-X collection. Payout status belongs to each attempt. Missing images may reflect gaps in the archive.' :
    'Amounts and status come from the archived application. Provider settlement was not independently checked. Image checksums are available alongside the evidence.');
  add(provenance,'a',legacy ? 'Collection notes and gaps ↗' : 'Integrity and omissions ↗').href =
    base + (legacy ? 'about/' : 'integrity/');
}
