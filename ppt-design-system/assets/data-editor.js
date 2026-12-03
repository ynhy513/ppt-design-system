/* Small data contracts and offline redraws; no network or HTML from cell values. */
window.DeckData = (() => {
  const label = (v, max = 40) => typeof v === 'string' && v.trim() && [...v].length <= max
    && !v.startsWith('=') && !/[\x00-\x1f]/.test(v);
  const record = v => v && typeof v === 'object' && !Array.isArray(v);
  const keys = (v, names) => record(v) && Object.keys(v).sort().join(',') === names.sort().join(',');
  function valid(d, kind) {
    if (kind === 'table') return keys(d, ['headers', 'rows']) && Array.isArray(d.headers)
      && d.headers.length >= 2 && d.headers.length <= 4 && d.headers.every(v => label(v))
      && new Set(d.headers).size === d.headers.length && Array.isArray(d.rows)
      && d.rows.length >= 1 && d.rows.length <= 6
      && d.rows.every(row => Array.isArray(row) && row.length === d.headers.length && row.every(v => label(v, 120)));
    return kind === 'chart' && keys(d, ['categories', 'series', 'unit']) && Array.isArray(d.categories)
      && d.categories.length >= 1 && d.categories.length <= 6 && d.categories.every(v => label(v, 30))
      && new Set(d.categories).size === d.categories.length && typeof d.unit === 'string'
      && [...d.unit].length <= 16 && !/[\x00-\x1f]/.test(d.unit) && Array.isArray(d.series)
      && d.series.length >= 1 && d.series.length <= 2 && new Set(d.series.map(s => s?.name)).size === d.series.length
      && d.series.every(s => keys(s, ['name','values']) && label(s.name) && Array.isArray(s.values)
        && s.values.length === d.categories.length && s.values.some(v => v !== null)
        && s.values.every(v => v === null || typeof v === 'number' && Number.isFinite(v)
          && v >= 0 && v <= (d.unit === '%' ? 100 : 1e12)));
  }
  const max = d => {
    if (d.unit === '%') return 100;
    const largest = Math.max(...d.series.flatMap(s => s.values.filter(v => v !== null)));
    const step = largest ? 10 ** Math.floor(Math.log10(largest)) : 1;
    return Math.max(1, Math.ceil(largest / step) * step);
  };
  const fits = (d,c) => c.kind === 'table' || ['flat','printed'].includes(c.finish ?? 'flat')
    && (c.finish !== 'printed' || c.chartType === 'bar') && c.palette.length >= d.series.length
    && (c.chartType !== 'line' || d.categories.length >= 2)
    && c.width-c.size*3.5 > c.width*.29 && c.height-c.size*2 > c.size*(2.7+d.categories.length)
    && (c.chartType !== 'bar' || (c.height-c.size*4.7)/d.categories.length >= c.size*d.series.length*1.4);
  function table(d, c, hidden = false) {
    const el = document.createElement('table');
    el.className = hidden ? 'data-alternative' : 'data-table';
    el.style.cssText = 'width:100%;height:100%;table-layout:fixed;border-collapse:collapse';
    const head = el.createTHead(), body = el.createTBody();
    [d.headers, ...d.rows].forEach((row, i) => {
      const tr = (i ? body : head).insertRow();
      tr.style.background = i ? c.fill : c.header;
      row.forEach(value => {
        const cell = document.createElement(i ? 'td' : 'th');
        if (!i) cell.scope = 'col';
        cell.style.cssText = `border:${c.stroke/16}cqw solid ${c.edge};padding:.3em .45em`;
        cell.textContent = value; tr.append(cell);
      });
    });
    return el;
  }
  function paint(node, d, c) {
    if (!valid(d, c.kind)) throw new Error('无效数据');
    if (c.kind === 'table') { node.replaceChildren(table(d,c)); return; }
    if (!fits(d,c)) throw new Error('图表区域过小或结构不匹配');
    const W=c.width,H=c.height,fs=c.size,top=fs*2.7,right=W-fs*3.5,bottom=H-fs*2;
    let left=W*.29;
    if (right<=left || bottom<=top+fs*d.categories.length) throw new Error('图表区域过小');
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
    const printed=c.finish==='printed';svg.dataset.finish=c.finish??'flat';
    svg.setAttribute('viewBox',`0 0 ${W} ${H}`); svg.setAttribute('role','img'); svg.setAttribute('aria-label',d.series.map(s=>s.name).join(', ')+' '+d.unit);
    svg.style.cssText=`width:100%;height:100%;font-family:${c.font};font-size:${fs}px;letter-spacing:${c.tracking*fs}px;fill:${c.ink}`;
    const add=(tag,attrs,text,parent=svg) => {
      const el=document.createElementNS(svg.namespaceURI,tag);
      for (const [k,v] of Object.entries(attrs)) el.setAttribute(k,v);
      if(text!==undefined) el.textContent=text;
      parent.append(el);return el;
    };
    const key='pr-'+[...c.palette,c.fill].map(x=>x.replace(/^#/, '')).join('-')+`-${Math.trunc(W*1000)}-${Math.trunc(H*1000)}`;
    if(printed){
      const defs=add('defs',{}),grain=add('pattern',{id:key+'-grain',patternUnits:'userSpaceOnUse',width:64,height:64},undefined,defs);
      add('rect',{width:64,height:64,fill:'#fff'},undefined,grain);let seed=173;
      for(let i=0;i<160;i++){
        seed=(Math.imul(1664525,seed)+1013904223)>>>0;const x=seed%640/10;
        seed=(Math.imul(1664525,seed)+1013904223)>>>0;const y=seed%640/10;
        add('circle',{cx:x,cy:y,r:.35+seed%9/10,fill:'#000',opacity:.75},undefined,grain);
      }
      const mask=add('mask',{id:key+'-wear',maskUnits:'userSpaceOnUse',x:0,y:0,width:W,height:H,style:'mask-type:luminance'},undefined,defs);
      add('rect',{width:'100%',height:'100%',fill:`url(#${key}-grain)`},undefined,mask);
      const hatch=add('pattern',{id:key+'-hatch',patternUnits:'userSpaceOnUse',width:16,height:16,patternTransform:'rotate(35)'},undefined,defs);
      add('rect',{width:16,height:16,fill:c.fill},undefined,hatch);add('rect',{width:8,height:16,fill:c.palette[0]},undefined,hatch);
    }
    const mark=(x,y,width,height,j,identity={})=>add('rect',{...identity,x,y,width,height,
      fill:printed&&j===0?`url(#${key}-hatch)`:c.palette[j],...(printed?{mask:`url(#${key}-wear)`}:{})});
    const text=(x,y,t,anchor='start')=>add('text',{x,y,'text-anchor':anchor},t);
    const line=(x,y,xx,yy,color)=>add('path',{d:`M${x},${y} L${xx},${yy}`,fill:'none',stroke:color,'stroke-width':c.stroke,
      ...(printed?{'stroke-dasharray':'1 6','stroke-linecap':'round'}:{})});
    const maximum=max(d);
    const legend=d.series.map((s,j)=>({s,j}));if(c.chartType==='bar')legend.reverse();
    legend.forEach(({s,j},i)=>{mark(i*W/2+fs*.25,fs*.4,fs*.7,fs*.7,j);text(i*W/2+fs*1.3,fs*1.1,s.name);});
    text(W-fs,fs*2.1,d.unit,'end');
    if(c.chartType==='bar') {
      for(let t=0;t<5;t++) { const x=left+(right-left)*t/4;line(x,top,x,bottom,c.edge);text(x,H-fs*.35,maximum*t/4,'middle'); }
      const rh=(bottom-top)/d.categories.length;
      d.categories.forEach((cat,i)=>{
        text(left-fs*.6,top+rh*(i+.5)+fs*.35,cat,'end');
        d.series.forEach((s,j)=>{
          const v=s.values[i],bh=rh*.65/d.series.length,y=top+rh*i+rh*.15+j*bh,bw=(right-left)*(v||0)/maximum;
          if(v!==null) mark(left,y,bw,bh*.85,j,{'data-series':j,'data-category':i});
          text(left+bw+fs*.25,y+bh*.68,v===null?'—':v);
        });
      });
    } else {
      left=fs*2.5;
      for(let t=0;t<5;t++){const y=bottom-(bottom-top)*t/4;line(left,y,right,y,c.edge);text(left-fs*.5,y+fs*.35,maximum*t/4,'end');}
      d.categories.forEach((cat,i)=>text(left+(right-left)*i/(d.categories.length-1),H-fs*.35,cat,'middle'));
      d.series.forEach((s,j)=>{
        let prev;
        s.values.forEach((v,i)=>{
          if(v===null){prev=undefined;return;}
          const x=left+(right-left)*i/(d.categories.length-1),y=bottom-(bottom-top)*v/maximum;
          if(prev) line(...prev,x,y,c.palette[j]);
          add('circle',{cx:x,cy:y,r:4,fill:c.palette[j]});text(x,y-fs*.4,v,i===0?'start':'middle');prev=[x,y];
        });
      });
    }
    const alt={headers:[d.unit||'Category',...d.series.map(s=>s.name)],
      rows:d.categories.map((cat,i)=>[cat,...d.series.map(s=>s.values[i]===null?'—':String(s.values[i]))])};
    node.replaceChildren(svg,table(alt,c,true));
  }
  function form(host, initial, kind, apply) {
    const d=structuredClone(initial), el=document.createElement('form');
    el.setAttribute('aria-label',kind==='chart'?'编辑图表数据':'编辑表格数据');
    const scroller=document.createElement('div');scroller.className='data-grid-scroll';
    scroller.tabIndex=0;scroller.setAttribute('role','region');scroller.setAttribute('aria-label','数据单元格');
    const grid=document.createElement('table');const header=grid.createTHead().insertRow();const body=grid.createTBody();
    const errors=document.createElement('p');errors.id='data-error';errors.setAttribute('role','status');
    const cell=(row,title,value,set,numeric=false,heading=false)=>{
      const td=document.createElement(heading?'th':'td'); if(heading) td.scope='col';
      const label=document.createElement('label');label.textContent=title;
      const input=document.createElement('input');input.type=numeric?'number':'text';
      input.name=title;input.value=value??'';input.setAttribute('aria-describedby','data-error');
      if(numeric){input.min='0';input.max=d.unit==='%'?'100':'1000000000000';input.step='any';}
      input.oninput=()=>{input.setCustomValidity('');input.removeAttribute('aria-invalid');errors.textContent='';};
      input.onchange=()=>set(numeric?(input.value===''?null:Number(input.value)):input.value);
      label.append(input);td.append(label);row.append(td);
    };
    if(kind==='chart'){
      cell(header,'单位',d.unit,v=>{d.unit=v;grid.querySelectorAll('input[type="number"]').forEach(n=>{n.max=v==='%'?'100':'1000000000000';});},false,true);
      d.series.forEach((s,j)=>cell(header,`系列 ${j+1}`,s.name,v=>{s.name=v;},false,true));
      d.categories.forEach((cat,i)=>{const row=body.insertRow();cell(row,`分类 ${i+1}`,cat,v=>{d.categories[i]=v;});
        d.series.forEach((s,j)=>cell(row,`数值 ${i+1}-${j+1}`,s.values[i],v=>{s.values[i]=v;},true));});
    }else{
      d.headers.forEach((h,j)=>cell(header,`列名 ${j+1}`,h,v=>{d.headers[j]=v;},false,true));
      d.rows.forEach((r,i)=>{const row=body.insertRow();r.forEach((v,j)=>cell(row,`单元格 ${i+1}-${j+1}`,v,x=>{r[j]=x;}));});
    }
    const button=document.createElement('button');button.type='submit';button.textContent='应用数据';
    el.onsubmit=e=>{
      e.preventDefault();
      try { if(!valid(d,kind)) throw new Error('请检查标签、数值范围和缺失项；百分比为 0–100。'); apply(JSON.stringify(d)); }
      catch(error){errors.textContent=error.message;const first=grid.querySelector('input');first.setAttribute('aria-invalid','true');first.focus();}
    };
    el.onkeydown=e=>{if(e.key==='Enter'&&e.isComposing)e.preventDefault();};
    scroller.append(grid);el.append(scroller,errors,button);host.replaceChildren(el);
  }
  return {valid,fits,paint,form};
})();
