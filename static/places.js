(() => {
  const {add,promptBox} = window.KeepsakeUI;
  const main = document.querySelector('#ks-places');

  async function api(action,fields={}) {
    const response = await fetch('/places',{method:'POST',redirect:'error',
      headers:{'Content-Type':'application/json'},body:JSON.stringify({action,...fields})});
    if (response.status===409) {
      const {detail} = await response.json();
      throw Error(detail==='Duplicate name'?'Choose a different name. This place already exists.':
        'This place or location has changed. Refresh and try again.');
    }
    if (!response.ok) throw Error('Place or source unavailable. Refresh and try again.');
    if (!['list','show'].includes(action)) window.KeepsakePersonal?.refreshBadges();
    return response.json();
  }

  function control(parent,label,callback) {
    const button=add(parent,'button',label,{type:'button',className:'ks-place-btn'});
    button.onclick=async ()=>{
      button.disabled=true;
      try { await callback(); }
      catch (error) {
        (button.closest('dialog') || main || document).querySelector('[role=status]').textContent=error.message;
      } finally { button.disabled=false; }
    };
    return button;
  }

  function fields(dialog,place,submit) {
    const name=add(add(dialog.body,'label','Place name',{className:'ks-person-field'}),'input','',
      {value:place?.name || '',maxLength:100,autocomplete:'off'});
    const notes=add(add(dialog.body,'label','Personal recollections',{className:'ks-person-field'}),'textarea','',
      {value:place?.memories || '',maxLength:4000,rows:5,spellcheck:false});
    control(dialog.body,place?'Save place':'Create place',async ()=>{
      if (!name.value.trim()) {name.focus();throw Error('Enter a place name.');}
      await submit({name:name.value,memories:notes.value});
    });
    name.focus();
  }

  async function choose(key,title) {
    const dialog=promptBox(key.pin?'Name this location':'Link to a place');
    const {box,status,body}=dialog;
    status.textContent=title;
    function done(result) {
      body.replaceChildren();
      status.textContent=key.pin?'Location named.':'Page linked.';
      add(body,'a','View place →',{href:'/places#'+result.id});
      box.lastElementChild.textContent='Done';
      if (key.pin) refreshMap();
    }
    try {
      const options=(await api('list',key)).filter(p=>!key.pin || !p.pin);
      const choices=add(body,'div','',{className:'ks-album-choices'});
      for (const p of options) {
        if (p.included) add(choices,'a',p.name+' · Linked ✓',{href:'/places#'+p.id});
        else control(choices,p.name,async ()=>done(await api(key.pin?'pin':'add',{...key,place:p.id,version:p.version})));
      }
      function create() {
        body.replaceChildren();
        fields(dialog,null,async values=>done(await api('create',{...key,...values})));
      }
      if (options.length) control(body,'New place',create);
      else create();
    } catch (error) { status.textContent=error.message; }
  }

  window.KeepsakePlaces={button(parent,{port,path,title}) {
    const button=control(parent,'+ Place',()=>choose({port,path,title:title.slice(0,300)},title));
    button.setAttribute('aria-label','Link place · '+title);
  }};

  async function refreshMap() {
    try {
      const places=await api('list');
      document.querySelectorAll('.atlas section[data-pin]').forEach((section,index)=>{
        const pin=section.dataset.pin;
        const place=places.find(p=>p.pin===pin);
        const heading=section.querySelector('h2');
        const label=place?.name || 'Location '+(index+1);
        const option=document.querySelector('#place').options[index+1];
        option.dataset.original ||= option.text;
        option.text=place?place.name+' · '+option.dataset.original:option.dataset.original;
        heading.replaceChildren();
        if (place) add(heading,'a',label+' →',{href:'/places#'+place.id});
        else {
          add(heading,'span',label);
          control(heading,'Name this location',()=>choose({pin},'Associate all memories at this approximate GPS position with one place.'));
        }
      });
    } catch (error) { document.querySelector('#map-status').textContent=error.message; }
  }
  if (document.querySelector('.atlas #atlas')) refreshMap();
  if (!main) return;
  const tools=main.querySelector('#album-tools');
  const grid=main.querySelector('#album-grid');
  const status=main.querySelector('#album-status');
  const heading=main.querySelector('h1');
  let sequence=0;

  function confirmChange(title,message,label,change) {
    const dialog=promptBox(title);
    dialog.status.textContent=message;
    control(dialog.body,label,async ()=>{await change();dialog.box.close();});
  }

  async function render() {
    const request=++sequence;
    const id=location.hash.slice(1);
    heading.textContent='Places';
    tools.replaceChildren();
    grid.replaceChildren();
    status.classList.remove('ks-empty');
    status.textContent='Loading…';
    if (id) add(tools,'a','← All places',{href:'/places'});
    try {
      const result=id?await api('show',{place:id}):await api('list');
      if (request!==sequence) return;
      status.classList.toggle('ks-empty', !id && !result.length);
      if (!id) {
        status.textContent='Name a location on the Memory Map or create a place here. Use + Place on a memory to link it, even without GPS.';
        control(tools,'New place',()=>{
          const dialog=promptBox('New place');
          fields(dialog,null,async values=>{
            location.hash=(await api('create',values)).id;
            dialog.box.close();
          });
        });
        for (const place of result) {
          const card=add(grid,'section');
          const link=add(card,'a','',{href:'#'+place.id});
          add(link,'h2',place.name);
          add(link,'small',(place.pin?'On map · ':'')+place.manual+' manual links');
        }
        return;
      }
      const key={place:id,version:result.version};
      const change=async (action,values={})=>{await api(action,{...key,...values});await render();};
      heading.textContent=result.name;
      status.textContent=result.memories || 'Use Edit place to record your recollections.';
      control(tools,'Edit place',()=>{
        const dialog=promptBox('Edit place');
        fields(dialog,result,async values=>{await change('edit',values);dialog.box.close();});
      });
      if (result.pin) {
        if (result.photos.length) add(tools,'a','Show on map',{href:'/map#'+result.pin});
        else add(tools,'span','GPS location unavailable');
        control(tools,'Disconnect map',()=>confirmChange('Disconnect map?',
          'GPS matches will disappear from this place. Manual links and originals will remain.',
          'Disconnect',()=>change('unpin')));
      }
      control(tools,'Delete place',()=>confirmChange('Delete this place?',
        'Remove the name, recollections and links? Original pages and GPS metadata will remain.',
        'Confirm deletion',async ()=>{await api('delete',key);location.hash='';}));
      function card(item,manual) {
        const section=add(grid,'section');
        const link=add(section,item.url?'a':'div','',item.url?{href:item.url}:{});
        window.KeepsakeUI.mediaLink(link, item);
        if (item.thumb) add(link,'img','',{src:item.thumb,alt:'',loading:'lazy'});
        add(link,'small',(manual?'Manual link':'GPS match')+' · '+item.collection);
        add(link,'h2',item.title);
        if (item.date) add(link,'span',item.date.slice(0,10)+' · '+item.basis);
        if (!item.url) add(link,'p','Source page unavailable');
        if (manual) control(section,'Unlink',()=>confirmChange('Unlink this page?',item.title,
          'Remove link',()=>change('remove',{member:item.id})));
      }
      for (const item of result.items) card(item,true);
      for (const item of result.photos) card(item,false);
      if (!grid.children.length) add(grid,'p','Choose + Place on any archive page to link it here.');
    } catch (error) { if (request===sequence) status.textContent=error.message; }
  }
  window.addEventListener('hashchange',render);
  render();
})();
