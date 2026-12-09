(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const model = JSON.parse(byId('deck-model').textContent);
  const embedded = JSON.parse(byId('deck-edits').textContent);
  const exportToken = location.protocol === 'http:' && byId('deck-export')
    ? JSON.parse(byId('deck-export').textContent) : null;
  const articles = [...document.querySelectorAll('main > article')];
  const key = 'ppt-design-system:' + model.base + ':' + location.pathname;
  const record = value => value && typeof value === 'object' && !Array.isArray(value);
  const own = (obj, id) => Object.hasOwn(obj, id);
  const maxImage = 6 * 1024 * 1024;
  const asJson = value => JSON.stringify(value).replaceAll('<', '\\u003c');
  const serializeEdits = () => JSON.stringify(edits, null, 2);
  const outline = document.createElement('div');
  outline.className = 'edit-outline';
  outline.setAttribute('aria-hidden', 'true');
  const handle = outline.appendChild(document.createElement('div'));
  handle.className = 'edit-grip';
  const boxInputs = ['left', 'top', 'width', 'height'].map(byId);
  const labelNames = {
    title: '标题', kicker: '页眉', folio: '页码', setup: '背景说明', decision: '决策说明',
    party: '参与方', mechanism: '机制', constraint: '约束', flow: '流向说明',
    milestone: '阶段', action: '行动', check: '验收', image: '图片', caption: '图注',
    lead: '导语', body: '正文', feedback: '双向闭环', checkpoints: '三阶段验收',
  };

  let active = Math.max(0, articles.findIndex(slide => '#' + slide.id === location.hash));
  let editing = false;
  let selectedLayer = '';
  let selectedSlot = '';
  let drag;
  let undoState;
  let typing = '';
  let pristineHtml;
  let edits = embedded;
  const page = () => articles[active];
  const spec = () => model.pages[page().id];
  const saved = () => edits.pages[page().id] || {};
  const editable = () => (edits.pages[page().id] ||= {});
  const boxOf = id => saved().boxes?.[id] || spec().boxes[id];
  const findLayer = (slide, name, group) => {
    const parent = group ? slide.querySelector(':scope > [data-layer="' + group + '"]') : slide;
    return parent.querySelector(':scope > [data-layer="' + name + '"]');
  };
  const originals = new Map();
  for (const slide of articles) {
    for (const entry of model.pages[slide.id].layers.filter(layer => layer.kind === 'image')) {
      const image = findLayer(slide, entry.layer, entry.group);
      image.draggable = false;
      originals.set(image, image.getAttribute('src'));
    }
  }

  function goodBox(box) {
    return Array.isArray(box) && box.length === 4 && box.every(v => Number.isFinite(v) && v >= 0 && v <= 100)
      && Math.min(box[2], box[3]) >= .5 && box[0] + box[2] <= 100.001 && box[1] + box[3] <= 100.001;
  }
  function goodText(text, entry) {
    return typeof text === 'string' && (text === '' || text.trim()) && [...text].length <= entry.limit
      && !/[\x00-\x08\x0b\x0c\x0e-\x1f]/.test(text);
  }
  function goodImage(url) {
    return typeof url === 'string' && url.length <= maxImage * 4 / 3 + 128
      && /^data:image\/(?:png|jpeg|webp);base64,[A-Za-z0-9+/]+={0,2}$/.test(url);
  }
  function goodData(value, entry, box) {
    if (value === '') return true;
    try {
      const data=JSON.parse(value),style=box ? {...entry.dataStyle,width:box[2]*16,height:box[3]*9} : entry.dataStyle;
      return typeof value === 'string' && [...value].length <= entry.limit
        && DeckData.valid(data, entry.kind) && DeckData.fits(data,style);
    } catch {return false;}
  }
  function validate(candidate) {
    if (!record(candidate) || candidate.version !== 1 || candidate.base !== model.base || !record(candidate.pages)
        || Object.keys(candidate).some(k => !['version', 'base', 'pages'].includes(k))) return false;
    return Object.entries(candidate.pages).every(([id, patch]) => {
      if (!own(model.pages, id) || !record(patch)) return false;
      const pageModel = model.pages[id];
      const validPatch = Object.entries(patch).every(([kind, items]) => {
        if (!record(items)) return false;
        if (kind === 'boxes') return Object.entries(items).every(([layer, box]) => own(pageModel.boxes, layer) && goodBox(box));
        if (kind !== 'slots' && kind !== 'images') return false;
        return Object.entries(items).every(([slot, value]) => {
          const entry = pageModel.layers.find(x => x.slot === slot);
          return kind === 'slots' ? entry?.kind === 'text' && goodText(value, entry)
            || ['chart','table'].includes(entry?.kind) && goodData(value, entry)
            : entry?.kind === 'image' && goodImage(value);
        });
      });
      return validPatch && pageModel.layers.filter(entry=>['chart','table'].includes(entry.kind)).every(entry=>
        goodData(patch.slots?.[entry.slot] ?? pageModel.slots[entry.slot],entry,
          patch.boxes?.[entry.layer] || pageModel.boxes[entry.layer]));
    });
  }

  function status(text) { byId('save-status').textContent = text; }
  function persist() {
    try {
      localStorage.setItem(key, JSON.stringify(edits));
      status('已保存在此浏览器');
    } catch {
      status('请另存 HTML 或导出修改');
    }
  }

  function remember(pageIndex = active) {
    undoState = { edits: structuredClone(edits), pageIndex };
    byId('undo').disabled = false;
  }

  function undo() {
    if (!undoState) return;
    const { edits: previous, pageIndex } = undoState;
    edits = previous;
    undoState = undefined;
    typing = '';
    byId('undo').disabled = true;
    articles.forEach(showSlide);
    if (active !== pageIndex) showPage(pageIndex);
    else refreshInspector();
    persist();
    status('已撤销上一步');
    warning();
  }
  function setBox(node, box) {
    ['left', 'top', 'width', 'height'].forEach((prop, i) => { node.style[prop] = box[i] + '%'; });
  }
  function showSlide(slide) {
    const { layers, boxes, slots, title, titleSlot } = model.pages[slide.id];
    const patch = edits.pages[slide.id] || {};
    for (const [id, box] of Object.entries(boxes)) setBox(findLayer(slide, id), patch.boxes?.[id] || box);
    for (const entry of layers) {
      const node = findLayer(slide, entry.layer, entry.group);
      if (entry.kind === 'image') {
        const url = patch.images?.[entry.slot] || originals.get(node);
        node.hidden = !url;
        if (url && node.getAttribute('src') !== url) node.src = url;
        if (!url) node.removeAttribute('src');
        continue;
      }
      const text = patch.slots?.[entry.slot] ?? slots[entry.slot];
      node.hidden = text === '';
      if (['chart','table'].includes(entry.kind)) {
        const box = patch.boxes?.[entry.layer] || boxes[entry.layer];
        if (text) DeckData.paint(node, JSON.parse(text), {...entry.dataStyle, width:box[2]*16, height:box[3]*9});
        else node.replaceChildren();
        continue;
      }
      const span = node.querySelector('span');
      const phrase = slots[entry.underline];
      const start = phrase ? text.indexOf(phrase) : -1;
      span.textContent = text;
      if (start >= 0 && text.indexOf(phrase, start + 1) < 0) {
        const u = document.createElement('u');
        u.style.cssText = 'text-underline-offset:.12em;text-decoration-thickness:.052em';
        u.textContent = phrase;
        span.replaceChildren(text.slice(0, start), u, text.slice(start + phrase.length));
      }
    }
    for (const motif of slide.querySelectorAll('.motif'))
      motif.hidden = [...motif.children].every(child => child.hidden);
    const index = articles.indexOf(slide);
    const label = patch.slots?.[titleSlot] || title;
    const option = byId('page-select').options[index];
    if (option) option.text = (index + 1) + ' · ' + label;
    if (slide === page()) byId('deck-title').textContent = label;
  }

  function reviewSlides(slides) {
    const inheritance = structuredClone(model.inheritance || {});
    for (const slide of slides) {
      const review = inheritance[slide.dataset.pattern];
      if (!review) continue;
      const {slots, omittableLayers} = model.pages[slide.id];
      const patches = edits.pages[slide.id]?.slots || {};
      const images = edits.pages[slide.id]?.images || {};
      (review.empty_slots ||= {})[slide.id] = Object.entries(omittableLayers).filter(([, bindings]) =>
        bindings.every(slot => (images[slot] ?? patches[slot] ?? slots[slot]) === '')).map(([layer]) => layer);
    }
    return [...DeckLayoutReview(slides, inheritance), ...DeckLayoutReview.text(slides)];
  }

  function warning() {
    const issues = reviewSlides([page()]);
    byId('layout-warning').textContent = issues.length ? '排版检查未通过：' + issues.slice(0, 3).join(' · ') : '';
  }

  function friendly(id) {
    const match = id.replace(/^(?:main|aside)-/, '').match(/^(.*?)(?:-(\d+))?$/);
    return (labelNames[match[1]] || match[1]) + (match[2] ? ' ' + match[2] : '');
  }
  function options(select, entries, placeholder) {
    select.replaceChildren(new Option(placeholder, ''), ...entries.map(([id, label]) => new Option(label, id)));
  }
  function refreshInspector() {
    byId('layer-select').value = selectedLayer;
    byId('slot-select').value = selectedSlot;
    const box = boxOf(selectedLayer);
    byId('geometry').hidden = !box;
    if (box) boxInputs.forEach((input, i) => { input.value = box[i]; });
    const entry = spec().layers.find(item => item.slot === selectedSlot);
    const textarea = byId('slot-text');
    textarea.hidden = entry?.kind !== 'text';
    byId('replace-image').hidden = entry?.kind !== 'image';
    byId('data-editor').hidden = !['chart','table'].includes(entry?.kind);
    if (['chart','table'].includes(entry?.kind)) {
      const value = saved().slots?.[selectedSlot] ?? spec().slots[selectedSlot];
      const count = entry.dataStyle.chartType === 'line' ? 2 : 1;
      const empty = entry.kind === 'table' ? {headers: ['', ''], rows: [['', '']]} :
        {unit: '', categories: Array(count).fill(''), series: [{name: '', values: Array(count).fill(null)}]};
      DeckData.form(byId('data-grid'), value ? JSON.parse(value) : empty, entry.kind, value=>{
        if(!goodData(value,entry,boxOf(entry.layer))) throw new Error('数据无效或超出此版式容量。');
        remember(); (editable().slots ||= {})[selectedSlot]=value;
        showSlide(page()); persist(); warning();
      });
    }
    if (entry?.kind === 'text') {
      textarea.maxLength = entry.limit;
      textarea.value = saved().slots?.[selectedSlot] ?? spec().slots[selectedSlot];
    }
    outline.remove();
    if (editing && box) {
      setBox(outline, box);
      page().append(outline);
    }
  }
  function showPage(index) {
    active = Math.max(0, Math.min(articles.length - 1, index));
    articles.forEach((slide, i) => { slide.hidden = i !== active; });
    byId('page-select').selectedIndex = active;
    byId('deck-title').textContent = saved().slots?.[spec().titleSlot] || spec().title;
    byId('page-intent').textContent = spec().intent;
    byId('page-counter').textContent = (active + 1) + ' / ' + articles.length;
    byId('previous').disabled = active === 0;
    byId('next').disabled = active === articles.length - 1;
    options(byId('layer-select'), Object.keys(spec().boxes).map(id => [id, friendly(id)]), '选择或点击图层');
    options(byId('slot-select'), spec().layers.map(item => [item.slot, friendly(item.slot)]), '选择文字、图片或数据');
    selectedLayer = selectedSlot = '';
    typing = '';
    refreshInspector();
    warning();
    try { history.replaceState(null, '', '#' + page().id); } catch { /* local browser restrictions */ }
  }

  function selectLayer(id, slot = '') {
    typing = '';
    selectedLayer = own(spec().boxes, id) ? id : '';
    selectedSlot = slot || spec().layers.find(entry => entry.layer === id && !entry.group)?.slot || '';
    refreshInspector();
  }

  function updateBox(box, save = true) {
    if (!selectedLayer || !goodBox(box)) return false;
    const dataEntry=spec().layers.find(entry=>entry.layer===selectedLayer && ['chart','table'].includes(entry.kind));
    const value = dataEntry && (saved().slots?.[dataEntry.slot] ?? spec().slots[dataEntry.slot]);
    if (value && !goodData(value, dataEntry, box)) {
      boxInputs.forEach((input,i)=>{input.value=boxOf(selectedLayer)[i];});
      status('图表区域过小，已保留原位置与字号'); return false;
    }
    if (box.every((value, i) => value === boxOf(selectedLayer)[i])) return false;
    if (save) remember();
    (editable().boxes ||= {})[selectedLayer] = box;
    setBox(findLayer(page(), selectedLayer), box);
    if (dataEntry) showSlide(page());
    setBox(outline, box);
    boxInputs.forEach((input, i) => { input.value = box[i]; });
    if (save) { persist(); warning(); }
    return true;
  }

  function download(name, type, value) {
    const url = URL.createObjectURL(new Blob([value], { type }));
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = name;
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  async function exportFile(format) {
    const buttons = ['export-pptx', 'export-pdf'].map(byId);
    if (buttons[0].disabled) return;
    byId('export-menu').open = false;
    await document.fonts.ready;
    const hidden = articles.map(slide => slide.hidden);
    let issues;
    try {
      articles.forEach(slide => { slide.hidden = false; });
      issues = reviewSlides(articles);
    } finally {
      articles.forEach((slide, index) => { slide.hidden = hidden[index]; });
    }
    if (issues.length) { status('请先调整排版：' + issues[0]); return; }
    const current = serializeEdits();
    buttons.forEach(button => { button.disabled = true; });
    byId('export-menu').open = false;
    status('正在生成 ' + format.toUpperCase() + '…');
    try {
      const response = await fetch('/export/' + format, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Deck-Session': exportToken },
        body: current,
      });
      if (!response.ok) throw new Error((await response.json()).error);
      const header = response.headers.get('Content-Disposition') || '';
      const name = header.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
      const file = await response.blob();
      download(name ? decodeURIComponent(name) : 'deck.' + format, file.type, file);
      const draft = response.headers.get('X-Deck-Delivery-Status') === 'draft';
      status(current === serializeEdits() ? (draft ? '已下载草稿' : '已下载当前稿') : '已下载点击时的版本，后续修改已保留');
    } catch (error) {
      const message = error instanceof TypeError ? '请确认本地编辑页仍在运行后重试' : error.message;
      status('导出失败 · ' + message);
    } finally {
      buttons.forEach(button => { button.disabled = false; });
    }
  }

  function setEditing(on) {
    editing = on;
    document.body.classList.toggle('is-editing', editing);
    byId('inspector').hidden = !editing;
    byId('download-html').hidden = !editing && !exportToken;
    byId('edit-mode').textContent = editing ? '返回演示' : '编辑';
    byId('edit-mode').setAttribute('aria-pressed', String(editing));
    refreshInspector();
    requestAnimationFrame(warning);
  }

  document.addEventListener('DOMContentLoaded', () => {
    pristineHtml = document.documentElement.outerHTML;
    try {
      const stored = JSON.parse(localStorage.getItem(key));
      if (validate(stored)) edits = stored;
    } catch { /* portable state is embedded in the document */ }
    for (const slide of articles) {
      byId('page-select').add(new Option((byId('page-select').length + 1) + ' · ' + model.pages[slide.id].title, slide.id));
      showSlide(slide);
    }
    showPage(active);
    if (exportToken) {
      byId('export-menu').hidden = false;
      byId('export-options').append(byId('download-html'));
      byId('download-edits').textContent = '下载修改备份';
      setEditing(true);
    }
    status(Object.keys(edits.pages).length ? '已加载修改' : '');
    document.fonts.ready.then(warning);
  });

  byId('previous').onclick = () => showPage(active - 1);
  byId('next').onclick = () => showPage(active + 1);
  byId('page-select').onchange = event => showPage(event.target.selectedIndex);
  byId('edit-mode').onclick = () => setEditing(!editing);
  byId('export-pptx').onclick = () => exportFile('pptx');
  byId('export-pdf').onclick = () => exportFile('pdf');
  byId('undo').onclick = undo;
  document.addEventListener('click', event => {
    if (!byId('export-menu').contains(event.target)) byId('export-menu').open = false;
  });
  byId('full-screen').onclick = () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else document.body.requestFullscreen?.().catch(() => status('浏览器未开启全屏'));
  };
  document.addEventListener('keydown', event => {
    const menu = byId('export-menu');
    if (event.key === 'Escape' && menu.open) {
      menu.open = false;
      menu.querySelector('summary').focus();
      return;
    }
    if (editing && (event.metaKey || event.ctrlKey) && !event.shiftKey && event.key.toLowerCase() === 'z'
        && !event.target.matches('input,select,textarea')) {
      event.preventDefault();
      undo();
      return;
    }
    if (event.altKey || event.metaKey || event.ctrlKey || event.target.matches('input,select,textarea,button')) return;
    if (['ArrowLeft', 'ArrowRight'].includes(event.key)) {
      event.preventDefault();
      showPage(active + (event.key === 'ArrowRight' ? 1 : -1));
    }
  });
  byId('layer-select').onchange = event => selectLayer(event.target.value);
  byId('slot-select').onchange = event => {
    const entry = spec().layers.find(item => item.slot === event.target.value);
    selectLayer(entry?.group || entry?.layer || '', event.target.value);
  };
  boxInputs.forEach(input => {
    input.onchange = () => {
      const values = boxInputs.map(field => field.valueAsNumber);
      if (!goodBox(values)) { refreshInspector(); status('位置或尺寸超出画布'); }
      else updateBox(values);
    };
  });
  byId('slot-text').onblur = () => { typing = ''; };
  byId('slot-text').oninput = event => {
    const entry = spec().layers.find(item => item.slot === selectedSlot);
    if (!entry || !goodText(event.target.value, entry)) { status('保留上一次有效文字'); return; }
    const previous = saved().slots?.[selectedSlot] ?? spec().slots[selectedSlot];
    if (event.target.value === previous) return;
    if (typing !== selectedSlot) {
      remember();
      typing = selectedSlot;
    }
    (editable().slots ||= {})[selectedSlot] = event.target.value;
    showSlide(page());
    persist();
    warning();
  };
  byId('replace-image').onclick = () => byId('image-file').click();
  byId('image-file').onchange = event => {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file) return;
    if (!/^image\/(?:png|jpeg|webp)$/.test(file.type) || file.size > maxImage) {
      status('请选择 6 MB 以内的 PNG、JPEG 或 WebP');
      return;
    }
    const id = page().id, slot = selectedSlot;
    const reader = new FileReader();
    reader.onload = () => {
      const image = new Image();
      image.onload = () => {
        if (image.width * image.height > 16000000) { status('图片尺寸过大'); return; }
        remember(articles.findIndex(slide => slide.id === id));
        ((edits.pages[id] ||= {}).images ||= {})[slot] = reader.result;
        showSlide(articles.find(slide => slide.id === id));
        persist();
      };
      image.onerror = () => status('无法打开这张图');
      image.src = reader.result;
    };
    reader.onerror = () => status('无法读取图片');
    reader.readAsDataURL(file);
  };

  byId('reset-page').onclick = () => {
    if (!own(edits.pages, page().id)) return;
    if (!confirm('恢复本页原始内容和图层位置？')) return;
    remember();
    delete edits.pages[page().id];
    showSlide(page());
    refreshInspector();
    persist();
    warning();
  };
  byId('download-edits').onclick = () => download('edits.json', 'application/json', serializeEdits());
  byId('download-html').onclick = () => {
    const copy = new DOMParser().parseFromString(pristineHtml, 'text/html');
    copy.getElementById('deck-edits').textContent = asJson(edits);
    copy.getElementById('deck-export')?.remove();
    download('演示-已编辑.html', 'text/html;charset=utf-8', '<!doctype html>\n' + copy.documentElement.outerHTML);
  };
  byId('load-edits').onclick = () => byId('edits-file').click();
  byId('edits-file').onchange = async event => {
    const file = event.target.files[0];
    event.target.value = '';
    if (!file) return;
    try {
      const update = JSON.parse(await file.text());
      if (!validate(update)) throw new Error('Invalid edit file');
      remember();
      edits = update;
      articles.forEach(showSlide);
      refreshInspector();
      persist();
      warning();
    } catch { status('修改文件无效或不属于这份演示'); }
  };

  const canvas = document.querySelector('main');
  canvas.addEventListener('dragstart', event => { if (editing) event.preventDefault(); });
  canvas.addEventListener('pointerdown', event => {
    if (!editing || event.button !== 0) return;
    const slide = page();
    const resize = event.target === handle;
    if (!resize) {
      const layers = [];
      for (let node = event.target; node && node !== slide; node = node.parentElement) {
        if (node.dataset?.layer) layers.push(node.dataset.layer);
      }
      const id = layers.at(-1);
      const entry = spec().layers.find(item => item.layer === layers[0] && (item.group || item.layer) === id);
      selectLayer(id, entry?.slot);
    }
    const start = boxOf(selectedLayer);
    if (!start) return;
    event.preventDefault();
    drag = { slide, id: event.pointerId, x: event.clientX, y: event.clientY, start, resize, changed: false };
    slide.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener('pointermove', event => {
    if (!drag || event.pointerId !== drag.id) return;
    const area = drag.slide.getBoundingClientRect();
    const dx = (event.clientX - drag.x) * 100 / area.width;
    const dy = (event.clientY - drag.y) * 100 / area.height;
    if (!drag.changed && Math.abs(dx) + Math.abs(dy) < .3) return;
    const [x, y, w, h] = drag.start;
    const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
    const values = drag.resize ? [x, y, clamp(w + dx, .5, 100 - x), clamp(h + dy, .5, 100 - y)]
      : [clamp(x + dx, 0, 100 - w), clamp(y + dy, 0, 100 - h), w, h];
    const next = values.map(v => Number(v.toFixed(3)));
    if (!goodBox(next) || next.every((value, i) => value === boxOf(selectedLayer)[i])) return;
    if (!drag.changed) remember();
    drag.changed = updateBox(next, false) || drag.changed;
  });
  for (const eventName of ['pointerup', 'pointercancel', 'lostpointercapture']) {
    canvas.addEventListener(eventName, event => {
      if (!drag || event.pointerId !== drag.id) return;
      const changed = drag.changed;
      drag = undefined;
      if (changed) { persist(); warning(); }
    });
  }
  canvas.addEventListener('dblclick', () => {
    if (editing && !byId('slot-text').hidden) byId('slot-text').focus();
  });
  window.addEventListener('resize', warning);
})();
