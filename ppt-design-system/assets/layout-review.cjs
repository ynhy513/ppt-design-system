/* Shared browser review for replay, PDF and the offline editor. */
function reviewRenderedInheritance(slides, inheritance) {
    const issues = [];
    for (const slide of slides) {
      const review = inheritance[slide.dataset.pattern];
      if (Object.keys(inheritance).length && !review) {
        issues.push(`${slide.id}: missing or unknown reviewed data-pattern ${slide.dataset.pattern || '<missing>'}`);
        continue;
      }
      const canvas = slide.getBoundingClientRect();
      if (review?.canvas_ratio !== undefined && (!Number.isFinite(review.canvas_ratio) || review.canvas_ratio <= 0 ||
          !canvas.width || !canvas.height || Math.abs(canvas.width / canvas.height - review.canvas_ratio) > .005))
        issues.push(`${slide.id}: canvas ratio differs from reviewed ${review.canvas_ratio}`);
      for (const required of review?.required_visuals || []) {
        const layer = [...slide.children].find(e => e.dataset.layer === required.layer);
        const box = layer?.getBoundingClientRect(), style = layer && getComputedStyle(layer);
        if (!layer || !box.width || !box.height || style.visibility === 'hidden' || Number(style.opacity) === 0 ||
            box.right <= canvas.left || box.left >= canvas.right || box.bottom <= canvas.top || box.top >= canvas.bottom)
          issues.push(`${slide.id}/${required.layer}: required visual ${required.id} is missing or invisible`);
      }
      if (review?.background) {
        const channels = review.background.slice(1,7).match(/../g).map(value => parseInt(value, 16));
        const expected = `rgb(${channels.join(', ')})`;
        const actual = getComputedStyle(slide).backgroundColor;
        if (actual !== expected) issues.push(`${slide.id}: expected background ${review.background}, got ${actual}`);
      }
      const bindings = structuredClone(review?.layers || {});
      for (const [name, max_lines] of Object.entries(review?.text_capacity || {})) {
        const key = Object.keys(bindings).find(id => (bindings[id].target || id) === name) || name;
        bindings[key] = {...bindings[key], max_lines};
      }
      for (const [name, binding] of Object.entries(bindings)) {
        const target = binding.target || name;
        const layer = [...slide.children].find(e => e.dataset.layer === target);
        if ((!layer || layer.hidden) && review?.empty_slots?.[slide.id]?.includes(target)) continue;
        if (!layer) {
          issues.push(`${slide.id}/${target}: reviewed layer is missing`);
          continue;
        }
        if ('box' in binding) {
          const transform = getComputedStyle(layer).transform;
          const matrix = new DOMMatrixReadOnly(transform === 'none' ? undefined : transform);
          const radians = (binding.rotation || 0) * Math.PI / 180;
          if ('rotation' in binding && (!matrix.is2D || Math.max(Math.abs(matrix.a-Math.cos(radians)),Math.abs(matrix.b-Math.sin(radians)),
              Math.abs(matrix.c+Math.sin(radians)),Math.abs(matrix.d-Math.cos(radians)),Math.abs(matrix.e),Math.abs(matrix.f))>.001))
            issues.push(`${slide.id}/${target}: rendered transform differs from reviewed rotation`);
          const previous = layer.style.getPropertyValue('transform'), priority = layer.style.getPropertyPriority('transform');
          let rect;
          try { layer.style.setProperty('transform','none','important'); rect=layer.getBoundingClientRect(); }
          finally { if(previous)layer.style.setProperty('transform',previous,priority);else layer.style.removeProperty('transform'); }
          const expected = binding.box;
          const actual = [(rect.left-canvas.left)/canvas.width*100,(rect.top-canvas.top)/canvas.height*100,
            rect.width/canvas.width*100,rect.height/canvas.height*100];
          if (!Array.isArray(expected) || expected.length !== 4 || expected.some((v,i)=>!Number.isFinite(v)||!Number.isFinite(actual[i])||Math.abs(v-actual[i])>.15))
            issues.push(`${slide.id}/${target}: rendered box differs from reviewed geometry`);
        }
        if ('font_size_cqw' in binding) {
          const walker = document.createTreeWalker(layer, NodeFilter.SHOW_TEXT);
          const sizes = new Set();
          for (let node = walker.nextNode(); node; node = walker.nextNode())
            if (node.data.trim()) sizes.add(parseFloat(getComputedStyle(node.parentElement).fontSize)/canvas.width*100);
          for (const actual of sizes)
            if (!Number.isFinite(actual) || !Number.isFinite(binding.font_size_cqw) || binding.font_size_cqw <= 0 || Math.abs(actual-binding.font_size_cqw)>.05)
              issues.push(`${slide.id}/${target}: expected ${binding.font_size_cqw}cqw, rendered ${actual.toFixed(3)}cqw`);
        }
        if (!('lines' in binding) && !('max_lines' in binding)) continue;
        const transform = layer.style.transform;
        let count;
        try {
          layer.style.transform = 'none';
          const span = layer.querySelector('span') || layer;
          const range = document.createRange();
          range.selectNodeContents(layer);
          const centers = [...range.getClientRects()].filter(rect => rect.width > 0)
            .map(rect => rect.top + rect.height / 2).sort((a, b) => a - b);
          const tolerance = parseFloat(getComputedStyle(span).lineHeight) / 2;
          count = 0;
          let previous = -Infinity;
          for (const center of centers) {
            if (center - previous < tolerance) continue;
            count++;
            previous = center;
          }
        } finally {
          layer.style.transform = transform;
        }
        if ('lines' in binding && count !== binding.lines) {
          issues.push(`${slide.id}/${target}: expected ${binding.lines} rendered lines, got ${count}`);
        }
        if ('max_lines' in binding && count > binding.max_lines) {
          issues.push(`${slide.id}/${target}: exceeds reviewed capacity of ${binding.max_lines} rendered lines, got ${count}`);
        }
      }
      const frame = slide.getBoundingClientRect();
      const overlap = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
        Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1;
      for (const region of review?.protected_regions || []) {
        const [x, y, w, h] = region.box;
        const area = {left: frame.left + frame.width*x/100, right: frame.left + frame.width*(x+w)/100,
          top: frame.top + frame.height*y/100, bottom: frame.top + frame.height*(y+h)/100};
        for (const layer of slide.querySelectorAll('.text, .data-layer, img[data-layer], div[data-layer]:not(.text):not(.data-layer):not(.motif)')) {
          if (layer.tagName === 'DIV' && !layer.classList.contains('text') && !layer.classList.contains('data-layer')
              && getComputedStyle(layer).backgroundColor === 'rgba(0, 0, 0, 0)') continue;
          let marks = [layer.getBoundingClientRect()];
          if (layer.classList.contains('text')) {
            marks = [];
            const walker = document.createTreeWalker(layer, NodeFilter.SHOW_TEXT);
            const range = document.createRange();
            for (let node = walker.nextNode(); node; node = walker.nextNode()) {
              for (const match of node.data.matchAll(/\S+/gu)) {
                range.setStart(node, match.index); range.setEnd(node, match.index + match[0].length);
                marks.push(...range.getClientRects());
              }
            }
          }
          if (marks.some(mark => overlap(mark, area)))
            issues.push(`${slide.id}/${layer.dataset.layer}: overlaps protected region ${region.id} (${region.reason})`);
        }
      }
    }
    return issues;
}

function reviewRenderedText(slides, collisions = true) {
    const issues = [];
    const context = document.createElement('canvas').getContext('2d');
    for (const slide of slides) {
      const glyphs = [];
      const unmarked = document.createTreeWalker(slide, NodeFilter.SHOW_TEXT);
      for (let node = unmarked.nextNode(); node; node = unmarked.nextNode()) {
        if (!node.data.trim() || node.parentElement.closest('.text,.data-alternative,script,style') ||
            (node.parentElement.closest('.data-layer') && node.parentElement.closest('svg text,.data-table td,.data-table th'))) continue;
        const style = getComputedStyle(node.parentElement), range = document.createRange();
        range.selectNode(node);
        if (style.visibility !== 'hidden' && Number(style.opacity) !== 0 &&
            [...range.getClientRects()].some(r=>r.width>0 && r.height>0)) {
          issues.push(`${slide.id}: visible text lacks a .text layer mapping; map custom HTML before delivery`);
          break;
        }
      }
      for (const text of slide.querySelectorAll('.text')) {
        if (!text.dataset.layer) {
          issues.push(`${slide.id}: text layer is missing data-layer; map custom HTML before delivery`);
          continue;
        }
        const range = document.createRange();
        // pre-wrap can place a trailing space beyond the line box. Measure ink-bearing text.
        const walker = document.createTreeWalker(text, NodeFilter.SHOW_TEXT);
        const lines = [];
        for (let node = walker.nextNode(); node; node = walker.nextNode()) {
          if (!node.data.trim()) continue;
          const style = getComputedStyle(node.parentElement);
          context.font = `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
          range.selectNodeContents(node);
          let hidden = ![...range.getClientRects()].some(r=>r.width>0 && r.height>0) ||
            style.visibility === 'hidden' || style.visibility === 'collapse';
          for (let parent = node.parentElement; parent && slide.contains(parent); parent = parent.parentElement)
            if (Number(getComputedStyle(parent).opacity) === 0) hidden = true;
          if (hidden) issues.push(`${slide.id}/${text.dataset.layer}: text is hidden; preserve confirmed slide content`);
          for (const match of node.data.matchAll(/\S+/gu)) {
            range.setStart(node, match.index);
            range.setEnd(node, match.index + match[0].length);
            const metrics = context.measureText(match[0]);
            for (const rect of range.getClientRects()) {
              // DOM ranges include the font's ascent/descent box, not just painted glyphs.
              // Use ink metrics only when they describe the same rendered font box.
              const valid = Number.isFinite(metrics.fontBoundingBoxAscent) &&
                Math.abs(metrics.fontBoundingBoxAscent + metrics.fontBoundingBoxDescent - rect.height) < 2;
              lines.push(valid ? {left:rect.left,right:rect.right,
                top:rect.top+metrics.fontBoundingBoxAscent-metrics.actualBoundingBoxAscent,
                bottom:rect.top+metrics.fontBoundingBoxAscent+metrics.actualBoundingBoxDescent} : rect);
            }
          }
        }
        const slot = text.getBoundingClientRect();
        const motif = text.closest('.motif');
        const name = motif ? `${motif.dataset.layer}/${text.dataset.layer}` : text.dataset.layer;
        if (lines.some(line => line.left < slot.left - 1 || line.right > slot.right + 1 ||
                               line.top < slot.top - 1 || line.bottom > slot.bottom + 1)) {
          issues.push(`${slide.id}/${name}: text exceeds its slot`);
        }
        if (!collisions) continue;
        for (const { name: other, lines: otherLines } of glyphs) {
          const overlaps = lines.some(a => otherLines.some(b =>
            Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 &&
            Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1));
          if (overlaps) issues.push(`${slide.id}: ${name} collides with ${other}`);
        }
        glyphs.push({ name, lines });
      }
      for (const layer of slide.querySelectorAll('.data-layer:not([hidden])')) {
        const box=layer.getBoundingClientRect();
        if (collisions && glyphs.some(g => g.lines.some(a =>
            Math.min(a.right,box.right)-Math.max(a.left,box.left)>1 &&
            Math.min(a.bottom,box.bottom)-Math.max(a.top,box.top)>1)))
          issues.push(`${slide.id}/${layer.dataset.layer}: page text overlaps the data frame`);
        const marks=[...layer.querySelectorAll('svg text, .data-table td, .data-table th')];
        const measured=[];
        for(const mark of marks){
          const range=document.createRange();range.selectNodeContents(mark);
          const lines=[...range.getClientRects()];
          if(lines.some(r=>r.left<box.left-1||r.right>box.right+1||r.top<box.top-1||r.bottom>box.bottom+1))
            issues.push(`${slide.id}/${layer.dataset.layer}: data label exceeds its frame`);
          if(collisions && lines.some(a=>measured.some(b=>Math.min(a.right,b.right)-Math.max(a.left,b.left)>1
              &&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1)))
            issues.push(`${slide.id}/${layer.dataset.layer}: data labels collide`);
          measured.push(...lines);
        }
        if(collisions && measured.some(a=>glyphs.some(g=>g.lines.some(b=>Math.min(a.right,b.right)-Math.max(a.left,b.left)>1
            &&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1))))
          issues.push(`${slide.id}/${layer.dataset.layer}: data labels collide with page text`);
      }
    }
    return issues;
}

if (typeof module !== 'undefined' && module.exports) module.exports = reviewRenderedInheritance;
else globalThis.DeckLayoutReview = reviewRenderedInheritance;

reviewRenderedInheritance.text = reviewRenderedText;
