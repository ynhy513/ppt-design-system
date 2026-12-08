const assert = require('node:assert/strict');
const { execFile } = require('node:child_process');
const { mkdtemp, readFile, rm, writeFile } = require('node:fs/promises');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { test } = require('node:test');
const { promisify } = require('node:util');

const run = promisify(execFile);

test('nontransparent RGB lines share the threshold in Chromium replay and PDF print', async () => {
  const folder = await mkdtemp(join(tmpdir(), 'deck-stroke-'));
  const input = join(folder, 'replay.html'), output = join(folder, 'deck.pdf');
  const runReplay = () => run(process.execPath, [join(__dirname, 'audit_replay.cjs'), input]);
  const runPdf = () => run(process.execPath, [join(__dirname, 'export_pdf.cjs'), input, output]);
  const slide = (color, opacity = 1) => writeFile(input, `<style>body{margin:0}article{width:100%;aspect-ratio:16/9}</style>
    <main><article id="p1"><svg class="vector" data-layer="probe" width="100%" height="100">
    <line x1="10%" y1="50" x2="90%" y2="50" stroke="${color}" stroke-opacity="${opacity}"
    stroke-width=".3" vector-effect="non-scaling-stroke"/></svg></article></main>`);
  try {
    for (const color of ['rgb(255,0,0)', 'rgb(0,255,0)', 'rgb(0,0,255)', 'rgba(255,0,0,.5)']) {
      await slide(color);
      await assert.rejects(runReplay, error => error.code === 2 &&
        JSON.parse(error.stdout).checks.every(check => check.issues.some(issue => issue.includes('stroke_too_thin'))));
    }
    await assert.rejects(runPdf, error => error.code === 2 && /stroke_too_thin/.test(error.stderr));
    await assert.rejects(readFile(output), {code: 'ENOENT'});
    for (const [color, opacity] of [['rgba(255,0,0,0)', 1], ['rgb(0,255,0)', 0]]) {
      await slide(color, opacity);
      assert.equal(JSON.parse((await runReplay()).stdout).passed, true);
      await runPdf();
    }
  } finally { await rm(folder, {recursive: true, force: true}); }
});

test('PDF uses the same fixed-asset byte requirement as the replay audit', async () => {
  const {createHash}=require('node:crypto');
  const folder=await mkdtemp(join(tmpdir(),'deck-fixed-pdf-'));
  const input=join(folder,'replay.html'), output=join(folder,'deck.pdf');
  const png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l9sAAAAASUVORK5CYII=';
  const requirement={page:'p',layer:'art',asset:'source-art',purpose:'Preserve reviewed artwork',sha256:'0'.repeat(64)};
  const exportPdf=()=>run(process.execPath,[join(__dirname,'export_pdf.cjs'),input,output]);
  try {
    await writeFile(input,`<main><article id="p"><img data-layer="art" width="50" height="50" src="data:image/png;base64,${png}"></article></main>`);
    await writeFile(join(folder,'make-report.json'),JSON.stringify({required_fixed_assets:[requirement]}));
    await assert.rejects(exportPdf,error=>{assert.equal(error.code,2);assert.match(error.stderr,/required fixed asset bytes do not match/);return true});
    await assert.rejects(readFile(output),{code:'ENOENT'});
    requirement.sha256=createHash('sha256').update(Buffer.from(png,'base64')).digest('hex');
    await writeFile(join(folder,'make-report.json'),JSON.stringify({required_fixed_assets:[requirement]}));
    await exportPdf();
    assert.equal((await readFile(output)).subarray(0,5).toString(),'%PDF-');
  } finally {await rm(folder,{recursive:true,force:true})}
});

test('reviewed PDF rejects wrapped titles and overflowing slots but allows hanging spaces', async () => {
  const folder = await mkdtemp(join(tmpdir(), 'deck-pdf-'));
  const input = join(folder, 'replay.html');
  const output = join(folder, 'deck.pdf');
  const exportPdf = () => run(process.execPath, [join(__dirname, 'export_pdf.cjs'), input, output]);
  const writeSlide = (title, height = 'auto') => writeFile(input, `<!doctype html><meta charset="utf-8">
    <style>.text { width: 130px; height: ${height}; font: 20px/24px monospace; white-space: pre-wrap; }</style>
    <main><article id="cover" data-pattern="cover" style="background:#E8ECE7">
    <div class="text" data-layer="title"><span>${title}</span></div>
    </article></main>`);
  try {
    await writeSlide('Book Desk\nDepartment of Information and Document Services');
    await writeFile(join(folder, 'inheritance-report.json'), JSON.stringify({
      cover: { background: '#E8ECE7', layers: { title: { lines: 2 } } },
    }));
    await assert.rejects(exportPdf, error => {
      assert.equal(error.code, 2);
      assert.match(error.stderr, /cover\/title: expected 2 rendered lines, got [3-9]/);
      return true;
    });
    await assert.rejects(readFile(output), { code: 'ENOENT' });

    await writeSlide('Book Desk\nOpen Daily', '24px');
    await assert.rejects(exportPdf, error => {
      assert.equal(error.code, 2);
      assert.match(error.stderr, /cover\/title: text exceeds its slot/);
      assert.doesNotMatch(error.stderr, /expected 2 rendered lines/);
      return true;
    });
    await assert.rejects(readFile(output), { code: 'ENOENT' });

    await writeSlide('0123456789 word');
    await exportPdf();
    assert.equal((await readFile(output)).subarray(0, 5).toString(), '%PDF-');
  } finally {
    await rm(folder, { recursive: true, force: true });
  }
});

test('reviewed PDF rejects measured capacity and background safe-area collisions', async () => {
  const folder = await mkdtemp(join(tmpdir(), 'deck-regions-'));
  const input = join(folder, 'replay.html'), output = join(folder, 'deck.pdf');
  const exportPdf = () => run(process.execPath, [join(__dirname, 'export_pdf.cjs'), input, output]);
  const writeSlide = text => writeFile(input, `<!doctype html><meta charset="utf-8"><style>
    article{position:relative;width:960px;height:540px;background:white}
    .text{position:absolute;left:70%;top:5%;width:25%;height:50%;font:24px/30px monospace;white-space:pre-wrap}
    </style><main><article id="p1" data-pattern="content"><div class="text" data-layer="title"><span>${text}</span></div></article></main>`);
  try {
    await writeSlide('A heading that wraps onto several lines');
    await writeFile(join(folder, 'inheritance-report.json'), JSON.stringify({content:{layers:{},text_capacity:{title:1}}}));
    await assert.rejects(exportPdf, error => {assert.match(error.stderr,/exceeds reviewed capacity of 1 rendered lines/);return true;});
    await assert.rejects(readFile(output),{code:'ENOENT'});
    await writeSlide('LOGO');
    await writeFile(join(folder, 'inheritance-report.json'), JSON.stringify({content:{layers:{},protected_regions:[
      {id:'brand',box:[70,5,25,15],reason:'Source logo is part of the raster background',evidence:'page 2 upper right'}]}}));
    await assert.rejects(exportPdf, error => {assert.match(error.stderr,/p1\/title: overlaps protected region brand/);return true;});
    await assert.rejects(readFile(output),{code:'ENOENT'});
    // An empty part of a text slot may cross a region; only visible ink should fail.
    await writeFile(join(folder, 'inheritance-report.json'), JSON.stringify({content:{layers:{},protected_regions:[
      {id:'footer',box:[70,40,25,10],reason:'Footer',evidence:'page 2 bottom'}]}}));
    await exportPdf();
    assert.equal((await readFile(output)).subarray(0,5).toString(),'%PDF-');
  } finally {await rm(folder,{recursive:true,force:true});}
});
