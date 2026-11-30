/* Validate reviewed layers in the browser, including automatic line wrapping. */
const { readFileSync } = require('node:fs');
const { dirname, resolve } = require('node:path');

function readOptionalReport(input, name) {
  try {
    return JSON.parse(readFileSync(resolve(dirname(resolve(input)), name), 'utf8'));
  } catch (error) {
    if (error.code === 'ENOENT') return {};
    throw error;
  }
}

const reviewRenderedInheritance = require('../assets/layout-review.cjs');

async function checkRenderedInheritance(pages, inheritance) {
  if (!Object.keys(inheritance).length) return [];
  return pages.evaluateAll(reviewRenderedInheritance, inheritance);
}

async function checkRenderedFonts(page) {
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
    const selector = 'main > article .text span, main > article .data-layer svg text, main > article .data-table th, main > article .data-table td';
    const {nodeIds} = await cdp.send('DOM.querySelectorAll', {nodeId: root.nodeId, selector});
    const declarations = await page.locator(selector).evaluateAll(nodes => nodes.map(node => ({
      page: node.closest('article').id, layer: node.closest('[data-layer]').dataset.layer,
      text: node.textContent, declared: getComputedStyle(node).fontFamily,
    })));
    const loadedFaces = await page.evaluate(() => [...document.fonts].filter(face => face.status === 'loaded')
      .map(face => face.family.replace(/^["']|["']$/g, '')));
    for (let i = 0; i < nodeIds.length; i++) {
      const row = declarations[i];
      const {fonts: actual} = await cdp.send('CSS.getPlatformFontsForNode', {nodeId: nodeIds[i]});
      fonts.push({...row, actual});
      const primary = row.declared.split(',')[0].trim().replace(/^["']|["']$/g, '');
      if (!/[A-Za-z]/u.test(row.text) || generic.has(primary.toLowerCase())) continue;
      // A loaded @font-face alias can differ from the font binary's internal family name.
      const customAlias = loadedFaces.some(name => normalize(name) === normalize(primary)) &&
        actual.some(font => font.isCustomFont && font.glyphCount > 0);
      if (!customAlias && !actual.some(font => font.glyphCount > 0 && [font.familyName, font.postScriptName].some(
        name => normalize(name) === normalize(primary)))) {
        issues.push(`${row.page}/${row.layer}: declared primary font ${primary} was not rendered; actual ${actual.map(f => f.familyName).join(', ') || 'none'}`);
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

module.exports = { checkRenderedInheritance, checkRenderedText, checkRenderedFonts, readOptionalReport };
