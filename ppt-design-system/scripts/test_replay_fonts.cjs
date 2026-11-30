const assert = require('node:assert/strict');
const {readFile, mkdtemp, rm, writeFile} = require('node:fs/promises');
const {tmpdir} = require('node:os');
const {join} = require('node:path');
const {test} = require('node:test');
const {execFile} = require('node:child_process');
const {promisify} = require('node:util');
const {checkRenderedFonts} = require('./replay_inheritance.cjs');
const {chromium} = require(process.env.REPLAY_PLAYWRIGHT_PACKAGE || 'playwright');
const run = promisify(execFile);

test('offline data editor uses the same grouped-label capacity as native/HTML writing', async () => {
  const window = {};
  require('node:vm').runInNewContext(await readFile(join(__dirname, '../assets/data-editor.js'), 'utf8'), {window});
  const data = {categories: ['Focus', 'Studio', 'Meeting', 'Workshop'], unit: 'handovers', series: [
    {name: 'Recorded', values: [72, 48, 40, 24]}, {name: 'Complete', values: [56, 36, 30, 18]}]};
  const config = {kind: 'chart', chartType: 'bar', width: 1296, height: 279, size: 31.11, palette: ['#000000', '#999999']};
  assert.equal(window.DeckData.fits(data, config), false);
  assert.equal(window.DeckData.fits(data, {...config, height: 585}), true);
});

test('loaded font aliases are not mistaken for missing internal family names', async t => {
  if (!process.env.REPLAY_TEST_FONT) return t.skip('Supply a licensed local test font via REPLAY_TEST_FONT');
  const font = (await readFile(process.env.REPLAY_TEST_FONT)).toString('base64');
  const browser = await chromium.launch({executablePath: process.env.REPLAY_CHROMIUM});
  try {
    const page = await browser.newPage({offline: true});
    await page.setContent(`<style>@font-face{font-family:TrialEmbedded;src:url(data:font/ttf;base64,${font})}</style>
      <main><article id="p1"><div class="text" data-layer="title" style="font:24px TrialEmbedded">
      <span>A loaded font alias</span></div></article></main>`);
    await page.evaluate(() => document.fonts.ready);
    const result = await checkRenderedFonts(page);
    assert.deepEqual(result.issues, []);
    assert(result.fonts[0].actual.some(font => font.isCustomFont));
  } finally { await browser.close(); }
});

test('actual fonts reject a missing primary, allow installed families and record generic fonts', async () => {
  const browser = await chromium.launch({executablePath: process.env.REPLAY_CHROMIUM});
  try {
    const page = await browser.newPage({offline: true});
    const setFont = family => page.setContent(`<main><article id="p1"><div class="text" data-layer="title"
      style="font:24px ${family}"><span>A real font probe</span></div></article></main>`);
    await setFont('DefinitelyMissingTrialFont, serif');
    let result = await checkRenderedFonts(page);
    assert.match(result.issues[0], /declared primary font DefinitelyMissingTrialFont was not rendered/);
    const actual = result.fonts[0].actual[0].familyName;
    await setFont(JSON.stringify(actual));
    result = await checkRenderedFonts(page);
    assert.deepEqual(result.issues, []);
    await setFont('monospace');
    result = await checkRenderedFonts(page);
    assert.deepEqual(result.issues, []);
    assert(result.fonts[0].actual.some(font => font.glyphCount > 0));
    await setFont('ui-sans-serif');
    assert.deepEqual((await checkRenderedFonts(page)).issues, []);
  } finally { await browser.close(); }
});

test('top/middle/bottom anchors keep their intended ordering at both replay sizes', async () => {
  const browser = await chromium.launch({executablePath: process.env.REPLAY_CHROMIUM});
  try {
    const page = await browser.newPage({offline: true});
    for (const width of [1200, 390]) {
      await page.setViewportSize({width, height: 900});
      await page.setContent(`<style>article{container-type:inline-size;width:100%;aspect-ratio:16/9;position:relative}
      .text{display:flex;position:absolute;top:20%;width:30%;height:50%;font:2cqw/1.2 monospace}
      span{white-space:pre-wrap}</style><article>${['flex-start', 'center', 'flex-end'].map((value,i) =>
        `<div class="text" style="left:${i*32}%;align-items:${value}"><span>First\nSecond</span></div>`).join('')}</article>`);
      const tops = await page.locator('span').evaluateAll(nodes => nodes.map(n => n.getBoundingClientRect().top));
      assert(tops[0] < tops[1] && tops[1] < tops[2]);
    }
  } finally { await browser.close(); }
});

test('PDF export stops on unavailable primary fonts even without an inheritance sidecar', async () => {
  const folder = await mkdtemp(join(tmpdir(), 'deck-font-'));
  const input = join(folder, 'replay.html'), output = join(folder, 'deck.pdf');
  try {
    await writeFile(input, `<main><article id="p1"><div class="text" data-layer="title"
      style="font:24px DefinitelyMissingTrialFont, serif"><span>Keep source typography</span></div></article></main>`);
    await assert.rejects(run(process.execPath, [join(__dirname, 'export_pdf.cjs'), input, output]), error => {
      assert.match(error.stderr, /declared primary font DefinitelyMissingTrialFont was not rendered/);
      return true;
    });
    await assert.rejects(readFile(output), {code: 'ENOENT'});
  } finally { await rm(folder, {recursive: true, force: true}); }
});

test('text collisions and text over data frames are checked even without inheritance metadata', async () => {
  const {checkRenderedText} = require('./replay_inheritance.cjs');
  const browser = await chromium.launch({executablePath: process.env.REPLAY_CHROMIUM});
  try {
    const page = await browser.newPage({offline: true});
    await page.setContent(`<style>article{position:relative;width:800px;height:450px}.text{position:absolute;width:500px;height:100px;font:24px/1.2 monospace}</style>
      <main><article id="p1"><div class="text" data-layer="title" style="top:20px"><span>Title collides here</span></div>
      <div class="text" data-layer="body" style="top:20px"><span>Body must move down</span></div></article></main>`);
    let issues = await checkRenderedText(page.locator('article'), {collisions:true});
    assert(issues.some(issue => issue.includes('collides with')));
    await page.locator('[data-layer="body"]').evaluate(node => { node.style.top='160px'; });
    assert.deepEqual(await checkRenderedText(page.locator('article'), {collisions:true}), []);
    await page.locator('article').evaluate(node => node.insertAdjacentHTML('beforeend',
      '<div class="data-layer" data-layer="chart" style="position:absolute;top:145px;width:550px;height:150px"></div>'));
    issues = await checkRenderedText(page.locator('article'), {collisions:true});
    assert(issues.some(issue => issue.includes('page text overlaps the data frame')));
  } finally { await browser.close(); }
});

test('unreviewed prose PDF rejects overlapping layers rather than only slot overflow', async () => {
  const folder = await mkdtemp(join(tmpdir(), 'deck-collision-'));
  const input=join(folder,'replay.html'), output=join(folder,'deck.pdf');
  try {
    await writeFile(input, `<style>.text{position:absolute;left:50px;top:80px;width:600px;height:90px;font:24px/1.2 monospace}</style>
      <main><article id="p1"><div class="text" data-layer="title"><span>Readable headline</span></div>
      <div class="text" data-layer="body"><span>Overlapping body</span></div></article></main>`);
    await assert.rejects(run(process.execPath,[join(__dirname,'export_pdf.cjs'),input,output]),error=>{
      assert.match(error.stderr,/collides with/);return true;
    });
    await assert.rejects(readFile(output),{code:'ENOENT'});
  } finally { await rm(folder,{recursive:true,force:true}); }
});
