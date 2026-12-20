const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 3, locale: 'pt-BR', isMobile: true, hasTouch: true });
  const p = await ctx.newPage();
  const B = 'http://127.0.0.1:8010';
  await p.goto(B + '/conta/cadastro');
  await p.fill('form[action^="/conta/cadastro"] input[name=email]', 'demo7@example.com');
  await p.fill('form[action^="/conta/cadastro"] input[name=password]', 'DemoPlanetIA2026!');
  await p.click('form[action^="/conta/cadastro"] button:not([type=button])');
  await p.waitForLoadState('networkidle');
  await p.goto(B + '/'); await p.waitForTimeout(800);
  // fecha diálogos de introdução/instalação, se houver
  for (const s of ['dialog[open] button[value=close]', 'dialog[open] .close', 'dialog[open] button']) { try { await p.click(s, { timeout: 800 }); } catch (e) {} }
  await p.screenshot({ path: '01_inicio.png' });
  await p.screenshot({ path: '01_inicio_full.png', fullPage: true });
  await p.setInputFiles('#file-input', process.argv[2] || 'jiboia.jpg');
  await p.waitForTimeout(300);
  await p.screenshot({ path: '02_foto.png' });
  await Promise.all([p.waitForNavigation(), (async()=>{ await p.click('#submit-btn'); await p.waitForTimeout(150); await p.screenshot({ path: '02_analisando.png' }); })()]);
  await p.waitForLoadState('networkidle'); await p.waitForTimeout(1500);
  for (const s of ['dialog[open] button']) { try { await p.click(s, { timeout: 800 }); } catch (e) {} }
  console.log('URL', p.url());
  await p.screenshot({ path: '03_resultado.png' });
  await p.screenshot({ path: '03_resultado_full.png', fullPage: true });
  const href = await p.locator('a[href^="/plantas/"]').filter({hasText: /ficha/i}).first().getAttribute('href'); console.log('FICHA', href); await p.goto(B + href); await p.waitForLoadState('networkidle'); await p.waitForTimeout(1200);
  for (const s of ['dialog[open] button']) { try { await p.click(s, { timeout: 800 }); } catch (e) {} }
  await p.screenshot({ path: '04_ficha.png' });
  await p.screenshot({ path: '04_ficha_full.png', fullPage: true });
  const bot = await p.locator('a').filter({hasText: /ficha botânica/i}).first().getAttribute('href'); console.log('BOT', bot);
  await p.goto(B + bot); await p.waitForLoadState('networkidle'); await p.waitForTimeout(1200);
  await p.screenshot({ path: '05_botanica.png' });
  await p.screenshot({ path: '05_botanica_full.png', fullPage: true });
  await b.close();
})();
