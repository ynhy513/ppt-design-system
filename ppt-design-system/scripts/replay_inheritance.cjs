/* Validate reviewed layers in the browser, including automatic line wrapping. */
const { readFileSync } = require('node:fs');
const { dirname, resolve } = require('node:path');
const { createHash } = require('node:crypto');

function readOptionalReport(input, name) {
  try {
    return JSON.parse(readFileSync(resolve(dirname(resolve(input)), name), 'utf8'));
  } catch (error) {
    if (error.code === 'ENOENT') return {};
    throw error;
  }
}

function readFixedAssetRequirements(input) {
  const receipt = readOptionalReport(input, 'receipt.json');
  const fromReceipt = (receipt.pages || []).flatMap(page => (page.required_fixed_assets || []).map(asset => ({
    ...asset, page: page.id,
  })));
  return fromReceipt.length ? fromReceipt : (readOptionalReport(input, 'make-report.json').required_fixed_assets || []);
}

async function checkFixedAssets(page, requirements) {
  const issues = [];
  for (const expected of requirements) {
    const images = page.locator(`main > article[id="${expected.page}"] > img[data-layer="${expected.layer}"]`);
    const source = await images.evaluateAll(matches => {
      if (matches.length !== 1) return null;
      const [image] = matches;
      const rect = image.getBoundingClientRect(), slide = image.parentElement.getBoundingClientRect();
      const style = getComputedStyle(image);
      const intersects = rect.left < slide.right && rect.right > slide.left && rect.top < slide.bottom && rect.bottom > slide.top;
      return image.complete && image.naturalWidth && rect.width && rect.height && intersects &&
        style.visibility === 'visible' && Number(style.opacity) > 0 ? image.currentSrc : null;
    });
    const label = `${expected.page}/${expected.layer} (${expected.asset}) — ${expected.purpose}`;
    const bytes = source?.match(/^data:image\/(?:png|jpeg|webp);base64,(.+)$/)?.[1];
    if (!bytes) issues.push(`${label}: required fixed asset is missing or invisible`);
    else if (createHash('sha256').update(Buffer.from(bytes, 'base64')).digest('hex') !== expected.sha256)
      issues.push(`${label}: required fixed asset bytes do not match`);
  }
  return issues;
}

const reviewRenderedInheritance = require('../assets/layout-review.cjs');

async function checkRenderedInheritance(pages, inheritance) {
  if (!Object.keys(inheritance).length) return [];
  return pages.evaluateAll(reviewRenderedInheritance, inheritance);
}

async function checkRenderedFonts(page, substitutions = []) {
  // FontFaceSet.check and computed font-family do not identify the font that drew the glyphs.
  const cdp = await page.context().newCDPSession(page);
  const fonts = [], issues = [];
  const normalize = value => (value || '').replace(/[\s_-]/gu, '').toLowerCase();
  const generic = new Set(['serif', 'sans-serif', 'monospace', 'system-ui', 'cursive', 'fantasy',
    'ui-serif', 'ui-sans-serif', 'ui-monospace', 'ui-rounded', 'math', 'emoji', 'fangsong']);
  try {
    await cdp.send('DOM.enable');
    await cdp.send('CSS.enable');
    const {root} = await cdp.send('DOM.getDocument');
    const selector = 'main > article .text span, main > article .text:not(:has(span)), main > article .data-layer svg text, main > article .data-table th, main > article .data-table td';
    const {nodeIds} = await cdp.send('DOM.querySelectorAll', {nodeId: root.nodeId, selector});
    const declarations = await page.locator(selector).evaluateAll(nodes => nodes.map(node => ({
      page: node.closest('article').id, layer: node.closest('[data-layer]')?.dataset.layer || '<unmapped>',
      group: node.closest('.motif')?.dataset.layer,
      text: node.textContent, declared: getComputedStyle(node).fontFamily,
    })));
    const eastAsian = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/gu;
    const mixed = {};
    if (substitutions.length) {
      const indexes = declarations.flatMap((row, index) =>
        substitutions.some(entry => entry.page === row.page &&
          entry.layers.join('/') === [row.group, row.layer].filter(Boolean).join('/')) &&
        row.text.match(eastAsian) && /[\p{Letter}\p{Number}]/u.test(row.text.replace(eastAsian, '')) ? [index] : []);
      if (indexes.length) {
        await page.locator(selector).evaluateAll((nodes, indexes) => {
          const container = document.createElement('div');
          container.id = 'replay-font-probes';
          container.style.cssText = 'position:absolute;left:-10000px;top:0;pointer-events:none';
          const east = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/gu;
          for (const index of indexes) {
            const source = nodes[index], style = getComputedStyle(source);
            for (const value of [source.textContent.match(east).join(''), source.textContent.replace(east, '')]) {
              const probe = container.appendChild(document.createElement('span'));
              for (const key of ['fontFamily', 'fontSize', 'fontStyle', 'fontWeight']) probe.style[key] = style[key];
              probe.textContent = value;
            }
          }
          document.body.append(container);
        }, indexes);
        try {
          const probes = await cdp.send('DOM.querySelectorAll', {nodeId: root.nodeId, selector: '#replay-font-probes > span'});
          for (let i = 0; i < indexes.length; i++) {
            mixed[indexes[i]] = await Promise.all(probes.nodeIds.slice(i * 2, i * 2 + 2).map(async nodeId =>
              (await cdp.send('CSS.getPlatformFontsForNode', {nodeId})).fonts));
          }
        } finally {
          await page.locator('#replay-font-probes').evaluate(element => element.remove());
        }
      }
    }
    const loadedFaces = await page.evaluate(() => [...document.fonts].filter(face => face.status === 'loaded')
      .map(face => face.family.replace(/^["']|["']$/g, '')));
    for (let i = 0; i < nodeIds.length; i++) {
      const row = declarations[i];
      const {fonts: actual} = await cdp.send('CSS.getPlatformFontsForNode', {nodeId: nodeIds[i]});
      const checks = [];
      fonts.push({...row, actual, substitutions: checks});
      const primary = row.declared.split(',')[0].trim().replace(/^["']|["']$/g, '');
      if (!row.text.trim()) continue;
      // A loaded @font-face alias can differ from the font binary's internal family name.
      const rendered = (family, fonts = actual) => (loadedFaces.some(name => normalize(name) === normalize(family)) &&
        fonts.some(font => font.isCustomFont && font.glyphCount > 0)) ||
        fonts.some(font => font.glyphCount > 0 && [font.familyName, font.postScriptName].some(
          name => normalize(name) === normalize(family)));
      if (/[A-Za-z]/u.test(row.text) && !generic.has(primary.toLowerCase()) && !rendered(primary)) {
        issues.push(`${row.page}/${row.layer}: declared primary font ${primary} was not rendered; actual ${actual.map(f => f.familyName).join(', ') || 'none'}`);
      }
      const address = [row.group, row.layer].filter(Boolean);
      for (const entry of substitutions.filter(entry => entry.page === row.page &&
          entry.layers.join('/') === address.join('/'))) {
        const east = row.text.match(eastAsian) && normalize(entry.east_asian) === normalize(entry.to);
        const other = /[\p{Letter}\p{Number}]/u.test(row.text.replace(eastAsian, '')) &&
          normalize(primary) === normalize(entry.to);
        const [eastFonts, otherFonts] = mixed[i] || [actual, actual];
        const missing = east && !rendered(entry.to, eastFonts) || other && !rendered(entry.to, otherFonts);
        const status = missing ? 'missing' : rendered(entry.to) ? 'rendered' : 'not_exercised';
        checks.push({from: entry.from, to: entry.to, status,
          ...(mixed[i] ? {east_asian_actual: eastFonts, other_actual: otherFonts} : {})});
        if (status === 'missing')
          issues.push(`${row.page}/${address.join('/')}: replacement font ${entry.to} was not rendered; actual ${actual.map(f => f.familyName).join(', ') || 'none'}`);
      }
    }
  } finally {
    await cdp.detach();
  }
  return {fonts, issues: [...new Set(issues)]};
}

async function checkRenderedText(pages, { collisions = false } = {}) {
  return pages.evaluateAll(reviewRenderedInheritance.text, collisions);
}

module.exports = { checkRenderedInheritance, checkRenderedText, checkRenderedFonts, readOptionalReport,
  checkFixedAssets, readFixedAssetRequirements };
