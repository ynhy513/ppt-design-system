/* Shared browser review for replay, PDF and the offline editor. */
function reviewRenderedInheritance(slides, inheritance) {
    const issues = [];
    for (const slide of slides) {
      const review = inheritance[slide.dataset.pattern];
      if (review?.background) {
        const channels = review.background.slice(1).match(/../g).map(value => parseInt(value, 16));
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
        if (!('lines' in binding) && !('max_lines' in binding)) continue;
        const target = binding.target || name;
        const layer = slide.querySelector(`:scope > .text[data-layer="${target}"]`);
        if (!layer) {
          issues.push(`${slide.id}/${target}: reviewed text layer is missing`);
          continue;
        }
        const transform = layer.style.transform;
        let count;
        try {
          layer.style.transform = 'none';
          const span = layer.querySelector('span');
          const range = document.createRange();
          range.selectNodeContents(span);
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

if (typeof module !== 'undefined' && module.exports) module.exports = reviewRenderedInheritance;
else globalThis.DeckLayoutReview = reviewRenderedInheritance;
