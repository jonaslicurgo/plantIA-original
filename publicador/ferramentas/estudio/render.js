// Renderiza páginas HTML locais em PNG (uso: node render.js '[["arte.html","arte.png",1080,1350], ...]').
const { chromium } = require('playwright');
(async () => {
  const jobs = JSON.parse(process.argv[2]);
  const b = await chromium.launch();
  for (const [html, png, w, h] of jobs) {
    const p = await b.newPage({ viewport: { width: w, height: h } });
    await p.goto('file://' + html);
    await p.evaluate(() => document.fonts.ready);
    await p.waitForTimeout(300);
    await p.screenshot({ path: png });
    await p.close();
  }
  await b.close();
})();
