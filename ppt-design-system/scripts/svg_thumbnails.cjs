// Decode source SVG as inert images in the existing offline Chromium runtime.
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(process.env.REPLAY_PLAYWRIGHT_PACKAGE || 'playwright');

async function main() {
  const [assets, temp] = process.argv.slice(2);
  const files = JSON.parse(fs.readFileSync(path.join(temp, 'files.json')));
  const browser = await chromium.launch({ executablePath: process.env.REPLAY_CHROMIUM });
  try {
    const page = await browser.newPage({ offline: true });
    const sizes = {};
    for (const file of files) {
      const svg = fs.readFileSync(path.join(assets, file)).toString('base64');
      const { size, png } = await page.evaluate(async bytes => {
        const img = new Image();
        img.src = 'data:image/svg+xml;base64,' + bytes;
        await img.decode();
        const size = [img.naturalWidth, img.naturalHeight];
        const scale = Math.min(216 / size[0], 128 / size[1], 1);
        const canvas = document.createElement('canvas');
        canvas.width = Math.max(1, Math.round(size[0] * scale));
        canvas.height = Math.max(1, Math.round(size[1] * scale));
        canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
        return { size, png: canvas.toDataURL('image/png').split(',')[1] };
      }, svg);
      sizes[file] = size;
      fs.writeFileSync(path.join(temp, file + '.png'), Buffer.from(png, 'base64'));
    }
    fs.writeFileSync(path.join(temp, 'sizes.json'), JSON.stringify(sizes));
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error.message); process.exitCode = 2; });
