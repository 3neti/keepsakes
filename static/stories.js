(() => {
  const {add,promptBox}=window.KeepsakeUI;
  const main=document.querySelector('#ks-stories');

  async function api(action,fields={}) {
    const response=await fetch('/stories',{method:'POST',redirect:'error',
      headers:{'Content-Type':'application/json'},body:JSON.stringify({action,...fields})});
    if (response.status===409) throw Error('The story or a linked profile changed. Refresh before saving.');
    if (!response.ok) throw Error('Check the entry and source page, then try again.');
    if (!['list','show'].includes(action)) window.KeepsakePersonal?.refreshBadges();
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

  function chapters(entries) {
    const dated=entries.filter(item=>item.day);
    const span=[4,7,10].find(size=>new Set(dated.map(item=>item.day.slice(0,size))).size>1) || 10;
    const groups=new Map();
    for (const item of entries) {
      const key=item.day.slice(0,span);
      if (!groups.has(key)) {
        const format={year:'numeric',timeZone:'UTC'};
        if (span>=7) format.month='long';
        if (span===10) format.day='numeric';
        const label=key?new Intl.DateTimeFormat('en',format).format(new Date(item.day+'T00:00:00Z')):'Undated';
        groups.set(key,{label,items:[]});
      }
      groups.get(key).items.push(item);
    }
    return [...groups.values()];
  }

  function bookPhoto(link,page) {
    const image=add(link,'img','',{alt:page.title,loading:'lazy'});
    const large=page.thumb.replace(/\/thumbs\/([a-f0-9]{12}\.jpg)$/, '/previews/$1');
    let fallback=large!==page.thumb;
    let finish;
    image.readyForPrint=new Promise(resolve=>{finish=resolve;});
    image.onload=()=>finish();
    image.onerror=()=>{
      if (fallback) {
        fallback=false;
        image.src=page.thumb;
      } else {
        image.replaceWith(document.createTextNode('Image unavailable · '));
        finish();
      }
    };
    image.src=large;
  }

  function book(story) {
    const groups=chapters(story.entries);
    document.body.classList.add('reading-story');
    main.querySelector('.eyebrow').textContent='Storybook';
    tools.replaceChildren();
    add(tools,'a','← Back to editor',{href:'#'+story.id});
    const navigation=add(tools,'nav');
    navigation.setAttribute('aria-label','Chapters');
    let current=0;
    const previous=control(navigation,'Previous',()=>show(current-1));
    const menu=add(navigation,'select');
    menu.setAttribute('aria-label','Chapter');
    const next=control(navigation,'Next',()=>show(current+1));
    const print=control(tools,'Print story',async ()=>{
      const images=[...pages.querySelectorAll('img')];
      status.textContent='Preparing all chapters…';
      for (const image of images) image.loading='eager';
      await Promise.all(images.map(image=>image.readyForPrint));
      if (!print.isConnected) return;
      status.textContent=progress();
      window.print();
    });
    const progress=()=> 'Chapter '+(current+1)+' of '+groups.length+' · '+groups[current].label;
    function show(index) {
      current=index;
      menu.selectedIndex=index;
      previous.disabled=index===0;
      next.disabled=index===groups.length-1;
      status.textContent=progress();
      [...pages.children].forEach((chapter,i)=>chapter.classList.toggle('inactive',i!==index));
      window.scrollTo(0,0);
    }
    menu.onchange=()=>show(menu.selectedIndex);
    groups.forEach(({label,items},i)=>{
      menu.add(new Option((i+1)+' · '+label,String(i)));
      const chapter=add(pages,'section','',{className:'book-chapter'});
      add(chapter,'h2',label);
      for (const item of items) {
        const entry=add(chapter,'div','',{className:'book-entry'});
        if (item.day && label!==dateLabel(item.day)) add(entry,'h3',dateLabel(item.day));
        content(story,item,entry,true);
      }
    });
    show(0);
  }

  const dateLabel=day=>day?new Intl.DateTimeFormat('en',{dateStyle:'long',timeZone:'UTC'}).format(new Date(day+'T00:00:00Z')):'Undated';

  function content(story,item,section,reading) {
    if (item.page) {
      const {url,title,thumb,collection}=item.page;
      const link=add(section,url?'a':'div','',url?{href:url}:{});
      window.KeepsakeUI.mediaLink(link, item.page);
      if (thumb && reading) bookPhoto(link,item.page);
      else if (thumb) add(link,'img','',{src:thumb,alt:'',loading:'lazy'});
      add(link,'small',collection+' · '+title+(url?(reading?'':' →'):' · Page unavailable'));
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
    if (story.entries.length) add(tools,'a','Read Storybook',{href:'#'+story.id+'/read',className:'open-book'});
    control(tools,'Write entry',()=>edit());
    control(tools,'Rename story',()=>titleForm(story));
    control(tools,'Delete story',()=>remove());
    for (const item of story.entries) {
      const section=add(pages,'section');
      add(section,'h2',dateLabel(item.day));
      content(story,item,section,false);
      const actions=add(section,'div','',{className:'ks-album-actions'});
      control(actions,'Edit entry',()=>edit(item));
      control(actions,'Remove',()=>remove(item));
    }
  }

  async function render() {
    const request=++sequence;
    const [id,mode]=location.hash.slice(1).split('/');
    document.body.classList.remove('reading-story');
    main.querySelector('.eyebrow').textContent='Personal library';
    pages.replaceChildren();
    tools.replaceChildren();
    heading.textContent='Stories';
    status.classList.remove('ks-empty');
    status.textContent='Loading…';
    if (id) add(tools,'a','← All stories',{href:'/stories'});
    try {
      const result=id?await api('show',{story:id}):await api('list');
      if (request!==sequence) return;
      status.classList.toggle('ks-empty', !id && !result.length);
      if (id && mode==='read' && result.entries.length) {
        heading.textContent=result.name;
        return book(result);
      }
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
