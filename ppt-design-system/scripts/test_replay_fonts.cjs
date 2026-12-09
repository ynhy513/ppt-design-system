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

test('every text run is checked for overflow, collisions, visibility, type and line count', async () => {
  const {checkRenderedText,checkRenderedInheritance}=require('./replay_inheritance.cjs');
  const browser=await chromium.launch({executablePath:process.env.REPLAY_CHROMIUM});
  try {
    const page=await browser.newPage({viewport:{width:1200,height:900}});
    const base='<style>body{margin:0}article{position:relative;width:1200px;height:675px;container-type:inline-size}.text{position:absolute;left:10%;top:10%;width:80%;height:20%;font:4cqw/1.2 sans-serif}</style><main><article id="p" data-pattern="cover">';
    await page.setContent(base+'<div class="text" data-layer="title"><span>Short</span><span style="position:absolute;top:170px">Outside its slot</span></div></article></main>');
    assert((await checkRenderedText(page.locator('article'))).some(x=>x.includes('exceeds its slot')));
    await page.setContent(base+'<div class="text" data-layer="title"><span>Short</span><span style="position:absolute;top:160px">Hidden collision</span></div><div class="text" data-layer="body" style="top:227.5px"><span>Another text</span></div></article></main>');
    assert((await checkRenderedText(page.locator('article'),{collisions:true})).some(x=>x.includes('collides with')));
    await page.setContent(base+'<div class="text" data-layer="title"><span>Correct </span><span style="font-size:6cqw">Wrong</span></div></article></main>');
    assert((await checkRenderedInheritance(page.locator('article'),{cover:{layers:{title:{font_size_cqw:4}}}})).some(x=>x.includes('expected 4cqw')));
    await page.setContent(base+'<div class="text" data-layer="title"><span>First</span><br><span>Second</span></div></article></main>');
    assert((await checkRenderedInheritance(page.locator('article'),{cover:{layers:{title:{lines:1}}}})).some(x=>x.includes('got 2')));
    assert.deepEqual(await checkRenderedText(page.locator('article')),[]);
    for (const css of ['display:none','visibility:hidden','opacity:0']) {
      await page.locator('.text').evaluate((e,css)=>e.style.cssText=css,css);
      assert((await checkRenderedText(page.locator('article'))).some(x=>x.includes('text is hidden')),css);
    }
  } finally {await browser.close()}
});

test('unmapped custom text fails instead of producing an empty audit pass', async () => {
  const {checkRenderedText}=require('./replay_inheritance.cjs');
  const browser=await chromium.launch({executablePath:process.env.REPLAY_CHROMIUM});
  try {
    const page=await browser.newPage();
    await page.setContent('<main><article id="p"><div class="custom-title">Unmapped title</div></article></main>');
    assert((await checkRenderedText(page.locator('article'))).some(x=>x.includes('lacks a .text layer mapping')));
    await page.locator('.custom-title').evaluate(e=>{e.classList.add('text');e.dataset.layer='title'});
    assert.deepEqual(await checkRenderedText(page.locator('article')),[]);
    await page.setContent('<main><article id="p"><div class="data-layer" data-layer="x"><h1>Unsupported custom prose</h1></div></article></main>');
    assert((await checkRenderedText(page.locator('article'))).some(x=>x.includes('lacks a .text layer mapping')));
    await page.setContent('<main><article id="p"><div class="data-layer" data-layer="x" style="width:400px;height:150px"><svg width="400" height="150"><text x="10" y="40">Supported data label</text></svg></div></article></main>');
    assert.deepEqual(await checkRenderedText(page.locator('article')),[]);
  } finally {await browser.close()}
});

test('rendered inheritance catches phone type clamps and a hidden required visual', async () => {
  const {checkRenderedInheritance}=require('./replay_inheritance.cjs');
  const browser=await chromium.launch({executablePath:process.env.REPLAY_CHROMIUM});
  try {
    const page=await browser.newPage();
    await page.setContent('<style>body{margin:0}article{position:relative;container-type:inline-size;width:100%;aspect-ratio:16/9}.text{position:absolute;left:10%;top:12%;width:80%;height:14%;font:4cqw/1.2 sans-serif}#mark{position:absolute;left:80%;top:60%;width:10%;height:20%;background:red}</style><main><article id="p" data-pattern="cover"><div class="text" data-layer="title">Short title</div><div id="mark" data-layer="mark"></div></article></main>');
    const report={cover:{canvas_ratio:16/9,layers:{title:{font_size_cqw:4,box:[10,12,80,14]}},required_visuals:[{id:'identity',layer:'mark'}]}};
    for(const width of[1200,390]){await page.setViewportSize({width,height:900});assert.deepEqual(await checkRenderedInheritance(page.locator('article'),report),[])}
    await page.locator('article').evaluate(e=>delete e.dataset.pattern);
    assert((await checkRenderedInheritance(page.locator('article'),report)).some(x=>x.includes('missing or unknown reviewed data-pattern')));
    await page.locator('article').evaluate(e=>e.dataset.pattern='cover');
    await page.locator('.text').evaluate(e=>e.style.transform='rotate(8deg)');report.cover.layers.title.rotation=8;
    assert.deepEqual(await checkRenderedInheritance(page.locator('article'),report),[]);
    await page.locator('.text').evaluate(e=>e.style.transform='scale(1.5)');
    assert((await checkRenderedInheritance(page.locator('article'),report)).some(x=>x.includes('rendered transform differs')));
    await page.locator('.text').evaluate(e=>e.style.transform='none');report.cover.layers.title.rotation=0;
    await page.addStyleTag({content:'.text{font-size:clamp(28px,4cqw,48px)}'});
    assert((await checkRenderedInheritance(page.locator('article'),report)).some(x=>x.includes('expected 4cqw')));
    await page.locator('#mark').evaluate(e=>e.style.opacity=0);
    assert((await checkRenderedInheritance(page.locator('article'),report)).some(x=>x.includes('required visual identity')));
  } finally {await browser.close()}
});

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
      style='font:24px ${family}'><span>A real font probe</span></div></article></main>`);
    await setFont('DefinitelyMissingTrialFont, serif');
    let result = await checkRenderedFonts(page);
    assert.match(result.issues[0], /declared primary font DefinitelyMissingTrialFont was not rendered/);
    const installed = process.env.REPLAY_TEST_FAMILY || (process.platform === 'darwin' ? 'Arial' : 'Liberation Sans');
    await setFont(JSON.stringify(installed));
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

test('actual CJK glyphs reject silent fallback and preserve explicit and generic roles', async () => {
  const browser = await chromium.launch({executablePath: process.env.REPLAY_CHROMIUM});
  try {
    const page = await browser.newPage({offline: true});
    const latin = process.env.REPLAY_TEST_FAMILY || (process.platform === 'darwin' ? 'Arial' : 'Liberation Sans');
    const cjk = process.env.REPLAY_TEST_CJK_FAMILY || (process.platform === 'darwin' ? 'PingFang SC' : 'Noto Sans CJK SC');
    const setup = (family, text) => page.setContent(`<html lang="zh-CN"><main><article id="p1">
      <div class="text" data-layer="title" style='font:24px ${family}'><span>${text}</span></div></article></main></html>`);
    await setup('DefinitelyMissingFidelityReviewFont, sans-serif', '原始标题');
    assert.match((await checkRenderedFonts(page)).issues.join(), /declared CJK font stack DefinitelyMissingFidelityReviewFont/);
    await setup('sans-serif', '原始标题');
    assert.deepEqual((await checkRenderedFonts(page)).issues, []);
    await setup(`"${latin}", "${cjk}", sans-serif`, '原始标题 Q4');
    const replacement = {page: 'p1', layers: ['title'], from: 'Former CJK', to: cjk, east_asian: cjk};
    const mixed = await checkRenderedFonts(page, [replacement]);
    assert.deepEqual(mixed.issues, []);
    assert.equal(mixed.fonts[0].substitutions[0].status, 'rendered');
    for (const text of ['2026 年度复盘', '年度复盘', '2026']) {
      await setup(`"${cjk}", sans-serif`, text);
      const result = await checkRenderedFonts(page, [{...replacement, from: 'Inter'}]);
      assert.deepEqual(result.issues, [], text);
      assert(result.fonts[0].actual.some(font => font.familyName === cjk && font.glyphCount > 0), text);
      assert.equal(result.fonts[0].substitutions[0].status, 'rendered', text);
    }
    await setup(`"${latin}", "${cjk}", sans-serif`, 'FY2026');
    assert.deepEqual((await checkRenderedFonts(page)).issues, []);
    await setup('DefinitelyMissingFidelityReviewFont, sans-serif', '2026');
    assert.match((await checkRenderedFonts(page)).issues.join(), /declared primary font DefinitelyMissingFidelityReviewFont/);
    await setup(`"${latin}", "Noto Sans CJK Missing Fixture", sans-serif`, '原始标题 Q4');
    assert.match((await checkRenderedFonts(page)).issues.join(), /declared CJK font stack .*Noto Sans CJK Missing Fixture/);
  } finally { await browser.close(); }
});

test('macOS glyph evidence distinguishes implicit partial fallback and explicit font order',
  {skip: process.platform !== 'darwin' && 'Uses macOS system CJK fonts'}, async () => {
    const browser = await chromium.launch({executablePath: process.env.REPLAY_CHROMIUM});
    try {
      const page = await browser.newPage({offline: true});
      const setup = (stack, text) => page.setContent(`<html lang="zh-CN"><main><article id="p1">
        <div class="text" data-layer="title" style='font:24px ${stack}'><span>${text}</span></div></article></main></html>`);
      const entry = {page: 'p1', layers: ['title'], from: 'Inter', to: 'PingFang SC', east_asian: 'PingFang SC'};
      for (const width of [1200, 390]) {
        await page.setViewportSize({width, height: 900});
        await setup('"PingFang SC", sans-serif', '年度복판');
        const implicit = await checkRenderedFonts(page, [entry]);
        assert.match(implicit.issues.join(), /did not account for all rendered glyphs/);
        assert.deepEqual(implicit.fonts[0].actual.map(face => [face.familyName, face.glyphCount]).sort(),
          [['Apple SD Gothic Neo', 2], ['PingFang SC', 2]]);
        assert.equal(implicit.fonts[0].substitutions[0].status, 'missing');
        await setup('"PingFang SC", "Apple SD Gothic Neo", sans-serif', '年度복판');
        const explicit = await checkRenderedFonts(page, [entry]);
        assert.deepEqual(explicit.issues, []);
        assert.equal(explicit.fonts[0].substitutions[0].status, 'rendered');
        await setup('"Arial Unicode MS", "PingFang SC", sans-serif', '2026 年度复盘');
        const primary = await checkRenderedFonts(page);
        assert.deepEqual(primary.issues, []);
        assert.deepEqual(primary.fonts[0].actual.map(face => [face.familyName, face.glyphCount]),
          [['Arial Unicode MS', 9]]);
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
