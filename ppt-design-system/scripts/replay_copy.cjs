/* Read the visible text of each produced slide, including SVG chart labels. */
const {resolve} = require('node:path');
const {pathToFileURL} = require('node:url');

function collect(slides) {
  const ink = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
  const alphas = new Map();
  function hasInk(color) {
    if (color === 'none') return false;
    if (!alphas.has(color)) {
      ink.clearRect(0, 0, 1, 1);
      ink.fillStyle = '#000';
      ink.fillStyle = color;
      ink.fillRect(0, 0, 1, 1);
      alphas.set(color, ink.getImageData(0, 0, 1, 1).data[3] > 0);
    }
    return alphas.get(color);
  }
  return slides.map(slide => {
    const grouped = new Map();
    const frame = slide.getBoundingClientRect();
    function add(element, text) {
      const layer = element.closest('[data-layer]');
      const motif = layer?.parentElement.closest('.motif');
      const layers = [motif?.dataset.layer, layer?.dataset.layer].filter(Boolean);
      const label = element.closest('svg text, th, td');
      const key = JSON.stringify(layers);
      if (!grouped.has(key)) grouped.set(key, {layers, labels: new Map(), text: ''});
      const row = grouped.get(key);
      if (label) row.labels.set(label, (row.labels.get(label) || '') + text);
      else row.text += text;
    }
    function visible(element, style = getComputedStyle(element)) {
      if (style.visibility !== 'visible') return false;
      for (let parent = element; parent; parent = parent.parentElement) {
        const current = getComputedStyle(parent);
        if (current.display === 'none' || current.contentVisibility === 'hidden' || Number(current.opacity) === 0) return false;
      }
      return true;
    }
    function verifyPaint(element, style, rects) {
      function unsupported(property) {
        const layer = element.closest('[data-layer]');
        throw new Error(`Copy visibility cannot be verified on ${slide.id}/${layer?.dataset.layer || '<unmapped>'}: ${property}`);
      }
      if (style.textTransform !== 'none') unsupported(`text-transform: ${style.textTransform}`);
      if (style.textOverflow !== 'clip' || !['none', ''].includes(style.webkitLineClamp))
        unsupported('text truncation');
      for (let parent = element; parent; parent = parent.parentElement) {
        const current = getComputedStyle(parent);
        for (const property of ['clipPath', 'maskImage', 'filter', 'backdropFilter'])
          if (current[property] && current[property] !== 'none') unsupported(property);
        if (current.clip !== 'auto' && current.clip) unsupported('clip');
        if (current.perspective !== 'none' || current.scale !== 'none' || current.rotate !== 'none' ||
            current.mixBlendMode !== 'normal') unsupported('individual transform, perspective or blending');
        if (current.transform !== 'none') {
          const m = new DOMMatrixReadOnly(current.transform);
          if (!m.is2D || Math.abs(m.a - m.d) > .0001 || Math.abs(m.b + m.c) > .0001 ||
              Math.abs(Math.hypot(m.a, m.b) - 1) > .0001) unsupported('unsupported transform');
        }
        // Editors lay slides out in a UI viewport. Only slide content contributes to the clipping proof.
        if (parent === slide || !slide.contains(parent)) continue;
        if (parent instanceof SVGElement) continue;
        const clipX = current.overflowX !== 'visible', clipY = current.overflowY !== 'visible';
        if (!clipX && !clipY) continue;
        if (current.transform !== 'none' || clipX && current.overflowClipMargin !== '0px')
          unsupported('transformed or extended overflow clipping');
        const box = parent.getBoundingClientRect();
        const left = box.left + parent.clientLeft, top = box.top + parent.clientTop;
        if (rects.some(rect => clipX && (rect.left < left - 1 || rect.right > left + parent.clientWidth + 1) ||
            clipY && (rect.top < top - 1 || rect.bottom > top + parent.clientHeight + 1)))
          unsupported('overflow clipping');
      }
      if (element instanceof SVGElement) {
        if (Number(style.fillOpacity) > 0 && hasInk(style.fill)) return true;
        return Number(style.strokeOpacity) > 0 && parseFloat(style.strokeWidth) > 0 && hasInk(style.stroke);
      }
      if (hasInk(style.webkitTextFillColor || style.color)) return true;
      if (style.textShadow !== 'none' || parseFloat(style.webkitTextStrokeWidth) > 0)
        unsupported('transparent fill with text stroke or shadow');
      return false;
    }
    const walker = document.createTreeWalker(slide, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const element = node.parentElement;
      if (element.closest('script, style, .data-alternative, svg title, svg desc') || !visible(element)) continue;
      range.selectNodeContents(node);
      const rects = [...range.getClientRects()].filter(rect => rect.width && rect.height);
      if (!rects.length || !rects.some(rect => rect.right > frame.left && rect.left < frame.right &&
          rect.bottom > frame.top && rect.top < frame.bottom)) continue;
      if (node.data.trim() && !verifyPaint(element, getComputedStyle(element), rects)) continue;
      add(element, node.data);
    }
    // Generated labels are not DOM text nodes, but still count as slide copy.
    for (const element of [slide, ...slide.querySelectorAll('*')]) {
      if (!visible(element) || !element.getClientRects().length) continue;
      for (const pseudo of ['::before', '::after']) {
        const style = getComputedStyle(element, pseudo);
        const {content} = style;
        if (content.startsWith('"') && content.length > 2 && visible(element, style) &&
            verifyPaint(element, style, [])) add(element, content.slice(1, -1));
      }
    }
    return {page: slide.id, rows: [...grouped.values()].map(row => ({
      layers: row.layers, text: row.text, labels: [...row.labels.values()],
    }))};
  });
}

async function main(inputs) {
  const {chromium} = require(process.env.REPLAY_PLAYWRIGHT_PACKAGE || 'playwright');
  const browser = await chromium.launch({executablePath: process.env.REPLAY_CHROMIUM});
  try {
    const audits = [];
    for (const input of inputs) {
      const page = await browser.newPage({offline: true, viewport: {width: 1200, height: 900}});
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      await page.route('**/*', route => /^file:|^data:/.test(route.request().url()) ? route.continue() : route.abort());
      await page.goto(pathToFileURL(resolve(input)).href);
      await page.evaluate(async () => {
        document.querySelectorAll('main > article').forEach(slide => { slide.hidden = false; });
        await document.fonts.ready;
      });
      const slides = await page.locator('main > article').evaluateAll(collect);
      if (errors.length || !slides.length) throw new Error(errors.join('; ') || 'No slides found');
      audits.push(slides);
      await page.close();
    }
    console.log(JSON.stringify(audits));
  } finally {
    await browser.close();
  }
}

main(process.argv.slice(2)).catch(error => {
  console.error(error.message);
  process.exitCode = 2;
});
