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
    const eastAsianFamily = /^(PingFang|Microsoft YaHei|Noto Sans CJK|Noto Serif CJK|Songti|STSong|Hiragino|SimHei|SimSun)/iu;
    const scripts = text => ({
      east: (text.match(eastAsian) || []).join(''),
      other: (text.replace(eastAsian, '').match(/[\p{Letter}\p{Number}]/gu) || []).join(''),
    });
    const mixed = {};
    const probesNeeded = declarations.flatMap((row, index) => {
      const {east, other} = scripts(row.text);
      return east && other ? [{index, east, other}] : [];
    });
    if (probesNeeded.length) {
        await page.locator(selector).evaluateAll((nodes, requests) => {
          const container = document.createElement('div');
          container.id = 'replay-font-probes';
          container.style.cssText = 'position:fixed;left:0;top:0;pointer-events:none';
          for (const {index, east, other} of requests) {
            const source = nodes[index], style = getComputedStyle(source);
            for (const value of [east, other]) {
              const probe = container.appendChild(document.createElement('span'));
              for (const key of ['fontFamily', 'fontSize', 'fontStyle', 'fontWeight']) probe.style[key] = style[key];
              probe.lang = source.closest('[lang]')?.lang || '';
              probe.textContent = value;
            }
          }
          document.body.append(container);
          container.getBoundingClientRect();
        }, probesNeeded);
        try {
          const probes = await cdp.send('DOM.querySelectorAll', {nodeId: root.nodeId, selector: '#replay-font-probes > span'});
          for (let i = 0; i < probesNeeded.length; i++) {
            mixed[probesNeeded[i].index] = await Promise.all(probes.nodeIds.slice(i * 2, i * 2 + 2).map(async nodeId =>
              (await cdp.send('CSS.getPlatformFontsForNode', {nodeId})).fonts));
          }
        } finally {
          await page.locator('#replay-font-probes').evaluate(element => element.remove());
        }
    }
    const loadedFaces = await page.evaluate(() => [...document.fonts].filter(face => face.status === 'loaded')
      .map(face => face.family.replace(/^["']|["']$/g, '')));
    for (let i = 0; i < nodeIds.length; i++) {
      const row = declarations[i];
      const {fonts: actual} = await cdp.send('CSS.getPlatformFontsForNode', {nodeId: nodeIds[i]});
      const checks = [];
      fonts.push({...row, actual, substitutions: checks});
      const families = row.declared.split(',').map(family => family.trim().replace(/^["']|["']$/g, ''));
      const [primary] = families;
      if (!row.text.trim()) continue;
      // A loaded @font-face alias can differ from the font binary's internal family name.
      const rendered = (family, fonts = actual) => (loadedFaces.some(name => normalize(name) === normalize(family)) &&
        fonts.some(font => font.isCustomFont && font.glyphCount > 0)) ||
        fonts.some(font => font.glyphCount > 0 && [font.familyName, font.postScriptName].some(
          name => normalize(name) === normalize(family)));
      const address = [row.group, row.layer].filter(Boolean);
      const layerSubstitutions = substitutions.filter(entry => entry.page === row.page &&
          entry.layers.join('/') === address.join('/'));
      const actualFaces = actual.filter(font => font.glyphCount > 0);
      // If Chromium supplies only one face for the real mixed run, it covered both scripts.
      // With multiple faces, an empty probe cannot establish which face drew either script.
      const [eastFonts, otherFonts] = mixed[i]?.map(faces => faces.length ? faces :
        (actualFaces.length === 1 ? actualFaces : [])) || [actual, actual];
      const {east, other} = scripts(row.text);
      const actualNames = faces => faces.map(font => font.familyName).join(', ') || 'none';
      if (other && !generic.has(primary.toLowerCase()) && !rendered(primary, otherFonts))
        issues.push(`${row.page}/${row.layer}: declared primary font ${primary} was not rendered; actual ${actualNames(otherFonts)}`);
      if (east && !generic.has(primary.toLowerCase())) {
        const genericIndex = families.findIndex(family => generic.has(family.toLowerCase()));
        const explicit = genericIndex < 0 ? families : families.slice(0, genericIndex);
        const role = layerSubstitutions.find(entry => normalize(entry.east_asian) === normalize(entry.to))?.to ||
          explicit.find(family => eastAsianFamily.test(family));
        const accepted = role ? [role] : explicit;
        if (!accepted.some(family => rendered(family, eastFonts)))
          issues.push(`${row.page}/${address.join('/')}: declared CJK font ${accepted.join(' / ')} was not rendered; actual ${actualNames(eastFonts)}`);
      }
      for (const entry of layerSubstitutions) {
        const missing = east && normalize(entry.east_asian) === normalize(entry.to) && !rendered(entry.to, eastFonts) ||
          other && normalize(primary) === normalize(entry.to) && !rendered(entry.to, otherFonts);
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
