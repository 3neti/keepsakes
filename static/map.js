(async () => {
  const canvas = document.querySelector('#atlas');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const menu = document.querySelector('#place');
  const status = document.querySelector('#map-status');
  const points = [...document.querySelectorAll('[data-lat]')].map((section,index)=>({
    section,index,lat:Number(section.dataset.lat),lon:Number(section.dataset.lon),
    count:section.querySelectorAll('.day-item').length
  }));
  const land = new Path2D();
  let cities = [], width, height, scale, lat, lon, pins, drag;
  const extent = key => {
    const values = points.map(p=>p[key]);
    return [Math.min(...values),Math.max(...values)];
  };
  const [west,east] = extent('lon'), [south,north] = extent('lat');
  const aspect = Math.max(.1,Math.cos((north+south)*Math.PI/360));
  function fit() {
    lon=(east+west)/2;
    lat=(north+south)/2;
    scale=Math.min((width-84)/Math.max(.4,(east-west)*aspect),(height-84)/Math.max(.4,north-south));
    draw();
  }
  const x = longitude => width/2+(longitude-lon)*scale*aspect;
  const y = latitude => height/2-(latitude-lat)*scale;
  function draw() {
    ctx.clearRect(0,0,width,height);
    ctx.save();
    ctx.translate(width/2,height/2);
    ctx.scale(scale*aspect,-scale);
    ctx.translate(-lon,-lat);
    ctx.fillStyle='#f4f2dc';
    ctx.fill(land,'evenodd');
    ctx.restore();
    pins=[];
    for (const point of points) {
      const px=x(point.lon), py=y(point.lat);
      if (px < -20 || py < -20 || px > width+20 || py > height+20) continue;
      let pin=pins.find(p=>Math.hypot(p.x-px,p.y-py)<42);
      if (!pin) {
        pin={x:px,y:py,items:[],count:0};
        pins.push(pin);
      }
      pin.items.push(point);
      pin.count+=point.count;
    }
    const boxes=pins.map(p=>[p.x,p.y,24,24]);
    ctx.font='13px system-ui';
    ctx.textAlign='center';
    ctx.textBaseline='middle';
    ctx.lineWidth=3;
    ctx.fillStyle='#485f58';
    ctx.strokeStyle='#fffef9';
    for (const [lng,lt,name] of cities) {
      const px=x(lng),py=y(lt);
      if (px<0 || px>width || py<10 || py>height-10) continue;
      const half=ctx.measureText(name).width/2+5;
      if (px<half || px>width-half || boxes.some(([a,b,w,h])=>Math.abs(px-a)<half+w && Math.abs(py-b)<12+h)) continue;
      boxes.push([px,py,half,12]);
      ctx.strokeText(name,px,py);
      ctx.fillText(name,px,py);
    }
    ctx.font='bold 14px system-ui';
    for (const pin of pins) {
      ctx.beginPath();
      ctx.arc(pin.x,pin.y,18,0,Math.PI*2);
      ctx.fillStyle=pin.items.some(p=>!p.section.hidden) && points.some(p=>p.section.hidden)?'#9b5027':'#214e40';
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle='white';
      ctx.fillText(pin.count,pin.x,pin.y);
    }
  }
  function select(items) {
    for (const p of points) p.section.hidden=!items.includes(p);
    menu.querySelector('[disabled]')?.remove();
    menu.value=items.length===1?String(items[0].index):'';
    if (items.length>1 && items.length<points.length) {
      const group=new Option('Selected group','group',false,true);
      group.disabled=true;
      menu.add(group);
    }
    status.textContent=items.reduce((sum,p)=>sum+p.count,0)+' memories shown · '+items.length+' of '+points.length+' locations';
    draw();
  }
  function reset() { fit(); select(points); }
  menu.onchange=()=>{
    if (!menu.value) return reset();
    const p=points[Number(menu.value)];
    lat=p.lat; lon=p.lon;
    scale=Math.max(scale,500);
    select([p]);
  };
  document.querySelector('#fit').onclick=reset;
  document.querySelector('#closer').onclick=()=>{scale=Math.min(60000,scale*2);draw();};
  document.querySelector('#farther').onclick=()=>{scale=Math.max(1,scale/2);draw();};
  canvas.onpointerdown=e=>{
    canvas.setPointerCapture(e.pointerId);
    drag={x:e.clientX,y:e.clientY,lon,lat,id:e.pointerId};
  };
  canvas.onpointermove=e=>{
    if (drag?.id!==e.pointerId) return;
    lon=drag.lon-(e.clientX-drag.x)/(scale*aspect);
    lat=drag.lat+(e.clientY-drag.y)/scale;
    draw();
  };
  canvas.onpointercancel=()=>{drag=null;};
  canvas.onpointerup=e=>{
    if (drag?.id!==e.pointerId) return;
    const moved=Math.hypot(e.clientX-drag.x,e.clientY-drag.y);
    drag=null;
    if (moved>6) return;
    const pin=pins.find(p=>Math.hypot(p.x-e.offsetX,p.y-e.offsetY)<=22);
    if (!pin) return;
    if (pin.items.length>1) {
      lon=pin.items[0].lon; lat=pin.items[0].lat;
      scale=Math.min(scale*3,60000);
    }
    select(pin.items);
  };
  new ResizeObserver(()=>{
    const initial=!width;
    width=canvas.clientWidth; height=canvas.clientHeight;
    const ratio=Math.min(devicePixelRatio,2);
    canvas.width=width*ratio; canvas.height=height*ratio;
    ctx.setTransform(ratio,0,0,ratio,0,0);
    fit();
    if (initial && location.hash) {
      const point=points.find(p=>p.section.dataset.pin===location.hash.slice(1));
      if (point) {menu.value=String(point.index);menu.onchange();}
    }
  }).observe(canvas);
  try {
    const response=await fetch('/static/geography.json',{redirect:'error'});
    const data=await response.json();
    for (const ring of data.land) {
      land.moveTo(...ring[0]);
      for (const point of ring) land.lineTo(...point);
      land.closePath();
    }
    cities=data.cities;
    if (width) draw();
  } catch {
    document.querySelector('.map-note').textContent='Offline geography unavailable. Memory locations are still selectable.';
  }
})();
