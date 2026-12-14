/* Read the visible text of each produced slide, including SVG chart labels. */
const {resolve} = require('node:path');
const {pathToFileURL} = require('node:url');

function collect(slide) {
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
  function hidden(style) {
    return style.display === 'none' || style.contentVisibility === 'hidden' || Number(style.opacity) === 0;
  }
  function visible(element, style = getComputedStyle(element)) {
    if (style.visibility !== 'visible' || hidden(style)) return false;
    for (let parent = element; parent; parent = parent.parentElement) {
      if (hidden(getComputedStyle(parent))) return false;
    }
    return true;
  }
  function unsupported(element, property) {
    const layer = element.closest('[data-layer]');
    throw new Error(`Copy visibility cannot be verified on ${slide.id}/${layer?.dataset.layer || '<unmapped>'}: ${property}`);
  }
  function verifyPaint(element, style, rects) {
    const reject = property => unsupported(element, property);
    if (style.textTransform !== 'none') reject(`text-transform: ${style.textTransform}`);
    if (style.textOverflow !== 'clip' || !['none', ''].includes(style.webkitLineClamp))
      reject('text truncation');
    for (let parent = element; parent; parent = parent.parentElement) {
      const current = getComputedStyle(parent);
      for (const property of ['clipPath', 'maskImage', 'filter', 'backdropFilter'])
        if (current[property] && current[property] !== 'none') reject(property);
      if (current.clip !== 'auto' && current.clip) reject('clip');
      if (current.perspective !== 'none' || current.scale !== 'none' || current.rotate !== 'none' ||
          current.mixBlendMode !== 'normal') reject('individual transform, perspective or blending');
      if (current.transform !== 'none') {
        const m = new DOMMatrixReadOnly(current.transform);
        if (!m.is2D || Math.abs(m.a - m.d) > .0001 || Math.abs(m.b + m.c) > .0001 ||
            Math.abs(Math.hypot(m.a, m.b) - 1) > .0001) reject('unsupported transform');
      }
      // The root scrollport is checked against the actual viewport after selecting the slide.
      if (parent === document.scrollingElement || parent instanceof SVGElement) continue;
      const clipX = current.overflowX !== 'visible', clipY = current.overflowY !== 'visible';
      if (!clipX && !clipY) continue;
      if (current.transform !== 'none' || current.overflowClipMargin !== '0px')
        reject('transformed or extended overflow clipping');
      const box = parent.getBoundingClientRect();
      const left = box.left + parent.clientLeft, top = box.top + parent.clientTop;
      if (rects.some(rect => clipX && (rect.left < left - 1 || rect.right > left + parent.clientWidth + 1) ||
          clipY && (rect.top < top - 1 || rect.bottom > top + parent.clientHeight + 1)))
        reject(`overflow clipping at ${parent.tagName.toLowerCase()}`);
    }
    if (rects.some(rect => rect.left < -1 || rect.top < -1 ||
        rect.right > document.documentElement.clientWidth + 1 ||
        rect.bottom > document.documentElement.clientHeight + 1)) reject('viewport clipping');
    if (element instanceof SVGElement) {
      if (Number(style.fillOpacity) > 0 && hasInk(style.fill)) return true;
      return Number(style.strokeOpacity) > 0 && parseFloat(style.strokeWidth) > 0 && hasInk(style.stroke);
    }
    if (hasInk(style.webkitTextFillColor || style.color)) return true;
    if (style.textShadow !== 'none' || parseFloat(style.webkitTextStrokeWidth) > 0)
      reject('transparent fill with text stroke or shadow');
    return false;
  }
  const walker = document.createTreeWalker(slide, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const element = node.parentElement;
    if (element.closest('script, style, .data-alternative, svg title, svg desc') || !visible(element)) continue;
    range.selectNodeContents(node);
    const rects = [...range.getClientRects()].filter(rect => rect.width && rect.height);
    if (!rects.length) continue;
    if (node.data.trim()) {
      if (!verifyPaint(element, getComputedStyle(element), rects)) continue;
      if (rects.some(rect => rect.left < frame.left - 1 || rect.right > frame.right + 1 ||
          rect.top < frame.top - 1 || rect.bottom > frame.bottom + 1)) unsupported(element, 'outside slide frame');
    }
    add(element, node.data);
  }
  // Computed content can contain unresolved counters, and pseudo-elements have no text ranges.
  for (const element of [slide, ...slide.querySelectorAll('*')]) {
    const own = getComputedStyle(element);
    const pseudos = own.display === 'list-item' ? ['::before', '::after', '::marker'] : ['::before', '::after'];
    for (const pseudo of pseudos) {
      const style = getComputedStyle(element, pseudo);
      const defaultMarker = pseudo === '::marker' && style.content === 'normal' &&
        (own.listStyleType !== 'none' || own.listStyleImage !== 'none');
      if (visible(element, style) && (defaultMarker || !['none', 'normal', '""'].includes(style.content)))
        unsupported(element, `CSS generated content ${pseudo}: ${style.content}`);
    }
  }
  return {page: slide.id, rows: [...grouped.values()].map(row => ({
    layers: row.layers, text: row.text, labels: [...row.labels.values()],
  }))};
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
      await page.evaluate(() => document.fonts.ready);
      const articles = await page.locator('main > article').all();
      const editor = await page.locator('#deck-model').count();
      const slides = [];
      for (const [index, article] of articles.entries()) {
        if (editor) {
          if (await page.locator('body.is-editing').count()) await page.locator('#edit-mode').click();
          await page.locator('#page-select').selectOption({index});
        } else {
          await article.evaluate(slide => {
            // Scroll the document, preserving clipping at any author-defined scroll container.
            const root = getComputedStyle(document.documentElement);
            const overflow = root.overflowY === 'visible' ? getComputedStyle(document.body).overflowY : root.overflowY;
            if (!['hidden', 'clip'].includes(overflow)) {
              const box = slide.getBoundingClientRect();
              window.scrollBy({top: box.top + (box.height - innerHeight) / 2, behavior: 'instant'});
            }
          });
        }
        slides.push(await article.evaluate(collect));
      }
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
