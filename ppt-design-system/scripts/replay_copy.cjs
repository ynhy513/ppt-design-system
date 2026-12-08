/* Read the visible text of each produced slide, including SVG chart labels. */
const {resolve} = require('node:path');
const {pathToFileURL} = require('node:url');

function collect(slides) {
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
    function visible(element) {
      const style = getComputedStyle(element);
      if (style.visibility !== 'visible') return false;
      for (let parent = element; parent && slide.contains(parent); parent = parent.parentElement) {
        const current = getComputedStyle(parent);
        if (current.display === 'none' || Number(current.opacity) === 0) return false;
      }
      return true;
    }
    const walker = document.createTreeWalker(slide, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const element = node.parentElement;
      if (element.closest('script, style, .data-alternative, svg title, svg desc') || !visible(element)) continue;
      range.selectNodeContents(node);
      if ([...range.getClientRects()].some(rect => rect.right > frame.left && rect.left < frame.right &&
        rect.bottom > frame.top && rect.top < frame.bottom && rect.width && rect.height))
        add(element, node.data);
    }
    // Generated labels are not DOM text nodes, but still count as slide copy.
    for (const element of [slide, ...slide.querySelectorAll('*')]) {
      if (!visible(element) || !element.getClientRects().length) continue;
      for (const pseudo of ['::before', '::after']) {
        const content = getComputedStyle(element, pseudo).content;
        if (content.startsWith('"') && content.length > 2) add(element, content.slice(1, -1));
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
