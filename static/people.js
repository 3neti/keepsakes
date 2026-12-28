(() => {
  const {add, promptBox} = window.KeepsakeUI;
  const main = document.querySelector('#ks-people');
  const roles = ['Related','Pictured','Conversation participant','Signer','Redeemer','Issuer'];

  async function api(action, fields = {}) {
    const reply = await fetch('/people', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({action,...fields}), redirect:'error'
    });
    if (reply.status === 409) {
      const detail = (await reply.json()).detail;
      if (detail === 'Duplicate profile') throw Error('This profile exists. Use a distinguishing label for someone else with the same name.');
      if (detail === 'Already linked') throw Error('This page is already linked.');
      throw Error('The profile changed in another tab. Refresh before editing.');
    }
    if (reply.status === 400 && action === 'biography') throw Error('Enter a valid birthday in the past or today.');
    if (!reply.ok) throw Error('Person or page unavailable. Refresh and try again.');
    if (!['list','show'].includes(action)) window.KeepsakePersonal?.refreshBadges();
    return reply.json();
  }

  function control(parent, label, callback) {
    const button = add(parent,'button',label,{type:'button',className:'ks-person-btn'});
    button.onclick = async () => {
      const feedback = (button.closest('dialog') || main).querySelector('[role=status]');
      button.disabled = true;
      try { await callback(); }
      catch (error) { feedback.textContent = error.message; }
      finally { button.disabled = false; }
    };
    return button;
  }

  function field(body, label, value, maxLength, type='input') {
    const wrapper = add(body,'label',label,{className:'ks-person-field'});
    return add(wrapper,type,'',{value,maxLength,autocomplete:'off',spellcheck:false});
  }

  function roleFields(body, link={}) {
    const label = add(body,'label','Relationship to this page',{className:'ks-person-field'});
    const role = add(label,'select');
    roles.forEach(text => role.add(new Option(text,text)));
    role.value = link.role || roles[0];
    const note = field(body,'Context (optional)',link.note || '',1000,'textarea');
    return () => ({role:role.value,note:note.value});
  }

  function filter(parent, grid) {
    const query = field(parent,'Find a person','',200);
    query.type = 'search';
    const empty = add(parent,'small','No matching people.',{hidden:true});
    query.oninput = () => {
      const term = query.value.trim().toLowerCase();
      for (const node of grid.children) node.hidden = !node.textContent.toLowerCase().includes(term);
      empty.hidden = Boolean(grid.querySelector(':scope > :not([hidden])'));
    };
    return query;
  }

  function personFields(parent, person={}) {
    const name = field(parent,'Name',person.name || '',100);
    const detail = field(parent,'Distinguishing label (optional)',person.detail || '',120);
    name.focus();
    return () => {
      if (!name.value.trim()) { name.focus(); throw Error('Enter a name.'); }
      return {name:name.value,detail:detail.value};
    };
  }

  function button(parent, {port,path,title}) {
    const key = {port,path,title:title.slice(0,300)};
    const trigger = add(parent,'button','+ Person',{type:'button',className:'ks-person-btn'});
    trigger.setAttribute('aria-label','Link person · ' + title);
    trigger.onclick = async () => {
      const {box,body,status} = promptBox('Link a person');
      status.textContent = title;
      function choose(person) {
        body.replaceChildren();
        status.textContent = person ? [person.name,person.detail].filter(Boolean).join(' · ') : 'Create a person and link this page.';
        const fields = person ? null : personFields(body);
        add(body,'p',title);
        const context = roleFields(body);
        control(body,person ? 'Link page' : 'Create and link',async () => {
          const result = await api(person ? 'link' : 'create',{...key,...context(),
            ...(person ? {person:person.id,version:person.version} : fields())});
          body.replaceChildren();
          status.textContent = 'Page linked.';
          add(body,'a','View person →',{href:'/people#'+result.id});
          box.lastElementChild.textContent = 'Done';
          box.lastElementChild.focus();
        });
      }
      try {
        const people = await api('list',key);
        if (!people.length) {choose();return;}
        const choices = document.createElement('div');
        choices.className = 'ks-album-choices';
        const query = filter(body,choices);
        control(body,'New person',()=>choose());
        body.append(choices);
        for (const person of people) {
          const label = [person.name,person.detail].filter(Boolean).join(' · ');
          if (person.linked) add(choices,'a',label+' · '+person.linked+' ✓',{href:'/people#'+person.id});
          else control(choices,label,()=>choose(person));
        }
        query.focus();
      } catch (error) { status.textContent = error.message; }
    };
  }
  window.KeepsakePeople = {button};
  if (!main) return;
  const tools = main.querySelector('#people-tools');
  const grid = main.querySelector('#people-grid');
  const status = main.querySelector('#people-status');
  const heading = main.querySelector('h1');
  let sequence = 0;

  function form(title, explanation, label, inputs, submit) {
    const dialog = promptBox(title);
    dialog.status.textContent = explanation;
    const values = inputs ? inputs(dialog.body) : () => ({});
    control(dialog.body,label,async () => {
      await submit(values());
      dialog.box.close();
    });
  }

  function directory(people) {
    status.classList.toggle('ks-empty', !people.length);
    status.textContent = people.length ? 'Open a profile to review its linked pages.' :
      'Create your first profile here or choose + Person on an archive page. You decide which records belong together.';
    if (people.length) filter(tools,grid);
    control(tools,'New person',()=>form('New person','Choose a name you recognize.','Create person',
      personFields,async values => {location.hash = (await api('create',values)).id;}));
    for (const person of people) {
      const card = add(grid,'a','',{href:'#'+person.id});
      if (person.thumb) add(card,'img','',{src:person.thumb,alt:'',loading:'lazy'});
      add(card,'h2',person.name);
      if (person.detail) add(card,'p',person.detail);
      add(card,'small',person.count + (person.count === 1 ? ' linked page' : ' linked pages'));
    }
  }

  function profile(person) {
    const key = {person:person.id,version:person.version};
    heading.textContent = person.name;
    const count = person.links.length;
    status.textContent = [person.detail, count ? count + (count===1?' linked page':' linked pages') :
      'Choose + Person on an archive page or the Timeline to add a link.'].filter(Boolean).join(' · ');
    const change = async (action, data) => { await api(action,{...key,...data});await render(); };
    control(tools,'Edit person',()=>form('Edit person','Changes apply only to this directory.','Save person',
      body=>personFields(body,person), values=>change('edit',values)));
    control(tools,'Delete person',()=>form('Delete this profile?',
      'Remove '+person.name+' and all their links and context notes? Archives, albums and Saved pages will stay intact.',
      'Delete profile',null,async ()=>{await api('delete',key);location.hash = '';}));
    const bio = person.biography;
    const panel = add(tools,'section','',{className:'profile-bio'});
    const portrait = person.links.find(item=>item.id===bio.portrait);
    if (portrait?.thumb) {
      const source = add(panel,'a','',{href:portrait.url});
      window.KeepsakeUI.mediaLink(source, portrait);
      add(source,'img','',{src:portrait.thumb,alt:'Open '+portrait.title});
    }
    const text = add(panel,'div');
    if (bio.relationship) add(text,'strong',bio.relationship);
    if (bio.birthday) {
      const birthday = new Intl.DateTimeFormat('en',{dateStyle:'long',timeZone:'UTC'});
      add(text,'p','Birthday · '+birthday.format(new Date(bio.birthday+'T00:00:00Z')));
    }
    if (bio.memories) add(text,'p',bio.memories);
    if (!portrait) add(text,'small','Choose a profile photo from a linked memory with a preview.');
    else if (!portrait.thumb) add(text,'small','Profile photo unavailable.');
    const actions = add(text,'div','',{className:'ks-album-actions'});
    control(actions,'Edit biography',()=>form('Edit biography','Optional. Visible to everyone with access to this library.',
      'Save biography',body=>{
        const relationship = field(body,'Relationship',bio.relationship || '',120);
        const birthday = field(body,'Birthday',bio.birthday || '',10);
        birthday.type = 'date';
        const memories = field(body,'Personal recollections',bio.memories || '',4000,'textarea');
        memories.rows = 6;
        return ()=>{
          if (!birthday.reportValidity()) throw Error('Complete the birthday or clear the field.');
          return {relationship:relationship.value,birthday:birthday.value,memories:memories.value};
        };
      },values=>change('biography',values)));
    if (portrait) control(actions,'Clear profile photo',()=>change('portrait',{link:''}));
    if (!count) return;
    function entry(item) {
      const card = add(grid,'section');
      const link = add(card,item.url?'a':'div','',item.url?{href:item.url}:{});
      window.KeepsakeUI.mediaLink(link, item);
      if (item.thumb) add(link,'img','',{src:item.thumb,alt:'',loading:'lazy'});
      add(link,'small',item.collection + ' · ' + item.role);
      add(link,'h3',item.title);
      if (item.date) add(link,'small',item.date.slice(0,10)+' · '+item.basis);
      if (!item.url) add(link,'p','Source page unavailable');
      if (item.note) add(card,'p',item.note);
      const row = add(card,'div','',{className:'ks-album-actions'});
      if (item.thumb && portrait !== item) control(row,'Use as profile photo',()=>change('portrait',{link:item.id}));
      if (portrait === item) add(row,'small','Profile photo');
      control(row,'Edit link',()=>form('Edit link',item.title,'Save link',body=>roleFields(body,item),
        values=>change('change',{link:item.id,...values})));
      control(row,'Unlink',()=>form('Unlink this page?',item.title+' and its source will remain. The link note will be removed.',
        'Remove link',null,()=>change('unlink',{link:item.id})));
    }

    const bar = add(tools,'div','',{className:'person-history'});
    add(bar,'h2','Personal timeline');
    const year = add(add(bar,'label','Year',{className:'ks-person-field'}),'select');
    year.add(new Option('All years',''));
    const yearOf = item => item.date.slice(0,4) || 'Undated';
    const years = [...new Set(person.links.map(yearOf))].sort();
    years.forEach(value => year.add(new Option(value,value)));
    year.disabled = years.length === 1;
    const order = add(add(bar,'label','Order',{className:'ks-person-field'}),'select');
    order.add(new Option('Oldest first','asc'));
    order.add(new Option('Newest first','desc'));
    order.disabled = person.links.filter(item=>item.date).length < 2;
    const summary = add(bar,'small');
    summary.setAttribute('role','status');
    const month = new Intl.DateTimeFormat('en',{month:'long',year:'numeric',timeZone:'UTC'});
    function draw() {
      grid.replaceChildren();
      const items = person.links.filter(item => !year.value || yearOf(item) === year.value);
      items.sort((a,b) => {
        if (!a.date || !b.date) return Boolean(b.date) - Boolean(a.date);
        return (order.value === 'asc' ? 1 : -1) * a.date.localeCompare(b.date);
      });
      summary.textContent = items.length + ' of ' + count + ' shown';
      let previous;
      for (const item of items) {
        const key = item.date.slice(0,7);
        if (key !== previous) {
          const title = key ? month.format(new Date(key+'-01T00:00:00Z')) : 'Undated';
          add(grid,'h2',title,{className:'person-month'});
          previous = key;
        }
        entry(item);
      }
    }
    year.onchange = order.onchange = draw;
    draw();
  }

  async function render() {
    const request = ++sequence;
    const id = location.hash.slice(1);
    grid.replaceChildren();
    tools.replaceChildren();
    status.classList.remove('ks-empty');
    status.textContent = 'Loading…';
    heading.textContent = 'People';
    if (id) add(tools,'a','← All people',{href:'/people'});
    try {
      const data = id ? await api('show',{person:id}) : await api('list');
      if (request === sequence) id ? profile(data) : directory(data);
    } catch (error) { if (request === sequence) status.textContent = error.message; }
  }
  window.addEventListener('hashchange',render);
  render();
})();
