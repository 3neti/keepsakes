(() => {
  const {add,promptBox}=window.KeepsakeUI;
  const main=document.querySelector('#ks-stories');

  async function api(action,fields={}) {
    const response=await fetch('/stories',{method:'POST',redirect:'error',
      headers:{'Content-Type':'application/json'},body:JSON.stringify({action,...fields})});
    if (response.status===409) throw Error('The story or a linked profile changed. Refresh before saving.');
    if (!response.ok) throw Error('Check the entry and source page, then try again.');
    return response.json();
  }

  function control(parent,label,callback) {
    const button=add(parent,'button',label,{type:'button',className:'ks-story-btn'});
    button.onclick=async ()=>{
      button.disabled=true;
      try { await callback(); }
      catch (error) {
        (button.closest('dialog') || main || document).querySelector('[role=status]').textContent=error.message;
      } finally { button.disabled=false; }
    };
    return button;
  }

  function field(parent,label,type,attrs={}) {
    return add(add(parent,'label',label,{className:'ks-person-field'}),type,'',
      {autocomplete:'off',...attrs});
  }

  function entryForm(dialog,refs,item,submit) {
    const body=dialog.body;
    const day=field(body,'Date (optional)','input',{type:'date',value:item.day || ''});
    const text=field(body,'Recollection','textarea',{rows:5,value:item.text || '',maxLength:8000,spellcheck:false});
    const place=field(body,'Place','select');
    place.add(new Option('No place',''));
    for (const [id,name] of Object.entries(refs.places)) place.add(new Option(name,id));
    place.value=refs.places[item.place]?item.place:'';
    const checks=[];
    if (Object.keys(refs.people).length) {
      const group=add(body,'fieldset','',{className:'story-people'});
      add(group,'legend','People');
      for (const [id,name] of Object.entries(refs.people)) {
        const label=add(group,'label');
        checks.push(add(label,'input','',{type:'checkbox',value:id,checked:item.people?.includes(id) || false}));
        add(label,'span',name);
      }
    }
    if ((item.place && !refs.places[item.place]) || item.people?.some(id=>!refs.people[id]))
      add(body,'p','Saving removes references to deleted profiles.');
    control(body,'Save entry',async ()=>{
      if (!day.reportValidity()) return;
      if (!item.page && !text.value.trim()) {text.focus();throw Error('Write a recollection first.');}
      await submit({day:day.value,text:text.value,place:place.value,people:checks.filter(c=>c.checked).map(c=>c.value)});
    });
  }

  window.KeepsakeStories={button(parent,{port,path,title,day}) {
    const button=control(parent,'+ Story',async ()=>{
      const dialog=promptBox('Add to story');
      const {body,status,box}=dialog;
      status.textContent=title;
      try {
        const [stories,refs]=await Promise.all([api('list'),api('choices')]);
        const select=field(body,'Story','select');
        select.add(new Option('New story',''));
        for (const story of stories) select.add(new Option(story.name,story.id));
        const name=field(body,'Story title','input',{maxLength:140});
        select.onchange=()=>{name.parentElement.hidden=Boolean(select.value);};
        entryForm(dialog,refs,{day,page:true},async values=>{
          const story=stories.find(s=>s.id===select.value);
          if (!story && !name.value.trim()) {name.focus();throw Error('Enter a story title.');}
          const result=await api(story?'add':'create',{...values,port,path,title:title.slice(0,300),
            ...(story?{story:story.id,version:story.version}:{name:name.value})});
          body.replaceChildren();
          status.textContent='Entry saved.';
          add(body,'a','Read story →',{href:'/stories#'+result.id});
          box.lastElementChild.textContent='Done';
        });
      } catch (error) {status.textContent=error.message;}
    });
    button.setAttribute('aria-label','Add to story · '+title);
  }};
  if (!main) return;
  const tools=main.querySelector('#album-tools'), pages=main.querySelector('#story-pages');
  const status=main.querySelector('[role=status]'), heading=main.querySelector('h1');
  let sequence=0;

  function titleForm(story) {
    const dialog=promptBox(story?'Rename story':'New story');
    const name=field(dialog.body,'Story title','input',{value:story?.name || '',maxLength:140});
    name.focus();
    control(dialog.body,'Save title',async ()=>{
      if (!name.value.trim()) throw Error('Enter a story title.');
      const result=await api(story?'rename':'create',{name:name.value,story:story?.id,version:story?.version});
      dialog.box.close();
      if (story) await render();
      else location.hash=result.id;
    });
  }

  function reader(story) {
    const key={story:story.id,version:story.version};
    heading.textContent=story.name;
    status.textContent=story.entries.length?'Oldest first · Undated entries appear last.':
      'Write a recollection or use + Story on a photograph or archive page.';
    function edit(item={}) {
      const dialog=promptBox(item.id?'Edit entry':'Write entry');
      dialog.status.textContent=item.page?.title || '';
      entryForm(dialog,story,item,async values=>{
        await api(item.id?'edit':'add',{...key,...values,entry:item.id});
        dialog.box.close();
        await render();
      });
    }
    function remove(item) {
      const dialog=promptBox(item?'Remove this entry?':'Delete this story?');
      dialog.status.textContent=(item?'This entry':'The story and all its entries')+' will be deleted. Original pages, people and places will remain.';
      control(dialog.body,item?'Remove entry':'Confirm deletion',async ()=>{
        await api(item?'remove':'delete',{...key,entry:item?.id});
        dialog.box.close();
        if (item) await render();
        else location.hash='';
      });
    }
    control(tools,'Write entry',()=>edit());
    control(tools,'Rename story',()=>titleForm(story));
    control(tools,'Delete story',()=>remove());
    for (const item of story.entries) {
      const section=add(pages,'section');
      add(section,'h2',item.day?new Intl.DateTimeFormat('en',{dateStyle:'long',timeZone:'UTC'}).format(new Date(item.day+'T00:00:00Z')):'Undated');
      if (item.page) {
        const {url,title,thumb,collection}=item.page;
        const link=add(section,url?'a':'div','',url?{href:url}:{});
        if (thumb) add(link,'img','',{src:thumb,alt:'',loading:'lazy'});
        add(link,'small',collection+' · '+title+(url?' →':' · Page unavailable'));
      }
      if (item.text) add(section,'p',item.text);
      const row=add(section,'div','',{className:'ks-album-actions'});
      for (const id of item.people) {
        if (story.people[id]) add(row,'a',story.people[id],{href:'/people#'+id});
        else add(row,'small','Person unavailable');
      }
      if (item.place) {
        if (story.places[item.place]) add(row,'a',story.places[item.place],{href:'/places#'+item.place});
        else add(row,'small','Place unavailable');
      }
      const actions=add(section,'div','',{className:'ks-album-actions'});
      control(actions,'Edit entry',()=>edit(item));
      control(actions,'Remove',()=>remove(item));
    }
  }

  async function render() {
    const request=++sequence;
    const id=location.hash.slice(1);
    pages.replaceChildren();
    tools.replaceChildren();
    heading.textContent='Stories';
    status.textContent='Loading…';
    if (id) add(tools,'a','← All stories',{href:'/stories'});
    try {
      const result=id?await api('show',{story:id}):await api('list');
      if (request!==sequence) return;
      if (id) return reader(result);
      status.textContent='Gather photographs, people and places around a memory. Start here or choose + Story on an archive page.';
      control(tools,'New story',()=>titleForm());
      for (const story of result) {
        const link=add(pages,'a','',{href:'#'+story.id});
        add(link,'h2',story.name);
        add(link,'small',story.count+(story.count===1?' entry':' entries'));
      }
    } catch(error) {if (request===sequence) status.textContent=error.message;}
  }
  window.addEventListener('hashchange',render);
  render();
})();
