/* Check actual Chromium output using the desktop screenshot bytes for both hashes and previews. */
const { createHash } = require('node:crypto');
const { mkdirSync, writeFileSync } = require('node:fs');
const { resolve } = require('node:path');
const { pathToFileURL } = require('node:url');
const { checkRenderedInheritance, checkRenderedText, checkRenderedFonts, readOptionalReport, checkFixedAssets, readFixedAssetRequirements } = require('./replay_inheritance.cjs');
const checkDecorations = require('./replay_decorations.cjs');

async function main() {
  const input = process.argv[2];
  const directory = process.argv[3] === '--screenshots-dir' && process.argv[4];
  if (!input || !(process.argv.length === 3 || (directory && process.argv.length === 5))) {
    throw new Error('Usage: node audit_replay.cjs /path/to/replay.html [--screenshots-dir DIR]');
  }
  const requiredAssets = readFixedAssetRequirements(input);
  const inheritance = readOptionalReport(input, 'inheritance-report.json');
  const { chromium } = require(process.env.REPLAY_PLAYWRIGHT_PACKAGE || 'playwright');
  const browser = await chromium.launch({
    executablePath: process.env.REPLAY_CHROMIUM,
  });
  try {
    const page = await browser.newPage({ offline: true, deviceScaleFactor: 1 });
    const checks = [];
    const errors = [];
    await page.route('**/*', route => /^file:|^data:/.test(route.request().url())
      ? route.continue() : route.abort());
    page.on('pageerror', error => errors.push(error.message));
    for (const width of [1200, 390]) {
      await page.setViewportSize({ width, height: 900 });
      await page.goto(pathToFileURL(resolve(input)).href);
      await page.evaluate(async () => {
        document.querySelectorAll('main > article').forEach(slide => { slide.hidden = false; });
        await Promise.all([document.fonts.ready, ...[...document.images].map(image => image.decode().catch(() => {}))]);
      });
      const pages = page.locator('main > article');
      if (await pages.count() === 0) throw new Error('No replay pages found');
      const issues = await pages.evaluateAll(slides => {
        const issues = [];
        const outside = (child, outer) => child.left < outer.left - 1 ||
          child.right > outer.right + 1 || child.top < outer.top - 1 || child.bottom > outer.bottom + 1;
        for (const slide of slides) {
          for (const image of slide.querySelectorAll('img')) {
            if (!image.complete || image.naturalWidth === 0) {
              issues.push(`${slide.id}/${image.dataset.layer}: image failed to load`);
            }
          }
          for (const layer of slide.querySelectorAll('[data-layer]')) {
            if (layer.style.transform && outside(layer.getBoundingClientRect(), slide.getBoundingClientRect())) {
              issues.push(`${slide.id}/${layer.dataset.layer}: transformed layer exceeds the canvas`);
            }
          }
          for (const vector of slide.querySelectorAll('svg.vector')) {
            const matrix = vector.getScreenCTM();
            const origin = new DOMPoint(0, 0).matrixTransform(matrix);
            const box = vector.getBoundingClientRect();
            const dimensions = vector.hasAttribute('viewBox') ? vector.viewBox.baseVal : box;
            const end = new DOMPoint(dimensions.width, dimensions.height).matrixTransform(matrix);
            if (Math.max(Math.abs(origin.x - box.left), Math.abs(origin.y - box.top),
                         Math.abs(end.x - box.right), Math.abs(end.y - box.bottom)) > 1) {
              issues.push(`${slide.id}/${vector.dataset.layer}: vector and slot coordinates diverge`);
            }
          }
        }
        if (document.documentElement.scrollWidth > window.innerWidth) issues.push('Horizontal page overflow');
        return issues;
      });
      issues.push(...await checkRenderedText(pages, { collisions: true }));
      issues.push(...await pages.evaluateAll(checkDecorations));
      issues.push(...await checkRenderedInheritance(pages, inheritance));
      const fontReview = await checkRenderedFonts(page, inheritance.font_substitutions || []);
      issues.push(...fontReview.issues);
      issues.push(...await checkFixedAssets(page, requiredAssets));
      const screenshots = {};
      if (width === 1200 && (!issues.length || directory)) {
        if (directory) mkdirSync(directory, { recursive: true });
        for (const [index, slide] of (await pages.all()).entries()) {
          const id = await slide.getAttribute('id');
          const png = await slide.screenshot({ animations: 'disabled' });
          if (directory) writeFileSync(resolve(directory, `slide-${String(index + 1).padStart(2, '0')}.png`), png);
          screenshots[id] = createHash('sha256').update(png).digest('hex');
        }
      }
      checks.push({ width, pages: await pages.count(), requiredFixedAssetChecks: requiredAssets.length,
        fonts: fontReview.fonts, issues, screenshots });
    }
    const passed = errors.length === 0 && checks.every(check => check.issues.length === 0);
    console.log(JSON.stringify({ passed, browser: browser.version(), errors, checks }, null, 2));
    if (!passed) process.exitCode = 2;
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(error.message);
  process.exitCode = 2;
});
