const { chromium, request } = require('playwright');
const fs = require('fs');
const LOG = process.env.LOG, OUT = process.env.OUT;
const PAGE = 'http://planet.meuqi.localhost:8765', APP = 'http://app.meuqi.localhost:8000';
const SDK = `document.cookie="_ttp=TTPe2eBrowser0001; Max-Age=3600; Path=/; Domain=meuqi.localhost";`;
async function setup(ctx, counter) {
  await ctx.route('**/analytics.tiktok.com/**', r => { counter.n++; r.fulfill({ contentType: 'text/javascript', body: SDK }); });
  await ctx.route('**/config.js', async r => {
    if (!r.request().url().startsWith(PAGE)) return r.continue();
    let t = fs.readFileSync('' + require('path').resolve(__dirname, '../../..') + '/pagina-vendas/site/config.js', 'utf8');
    t = t.replace('enabled: false, cookieDomain: "meuqi.ia.br"', 'enabled: true, cookieDomain: "meuqi.localhost"')
         .replace('appUrl: "https://app-planet.meuqi.ia.br"', `appUrl: "${APP}"`);
    r.fulfill({ contentType: 'text/javascript', body: t });
  });
}
const queue = p => p.evaluate(() => (window.ttq || []).filter(x => Array.isArray(x)).map(x => JSON.parse(JSON.stringify(x))));
const events = () => fs.existsSync(LOG) ? fs.readFileSync(LOG, 'utf8').trim().split('\n').filter(Boolean).map(l => JSON.parse(l).data[0]) : [];
(async () => {
  const b = await chromium.launch(); const R = {};
  // ---------- aceitar na página de vendas ----------
  const ctx = await b.newContext({ viewport: { width: 1280, height: 860 } }); const c = { n: 0 }; await setup(ctx, c);
  const sp = await ctx.newPage();
  await sp.goto(`${PAGE}/?ttclid=E2EclickID000001&utm_source=tiktok&utm_medium=paid&utm_campaign=lancamento`, { waitUntil: 'networkidle' });
  R.vendas_aviso_visivel = await sp.isVisible('.ads-bar'); R.vendas_pixel_antes_aceite = c.n;
  await sp.click('[data-c="accept"]'); await sp.waitForTimeout(500);
  R.vendas_pixel_depois_aceite = c.n; R.vendas_fila = await queue(sp);
  R.cookie_consentimento = (await ctx.cookies()).filter(k => k.name === 'planet_ads_consent').map(k => k.domain + '=' + k.value.split('.')[0]);
  const [ap] = await Promise.all([ctx.waitForEvent('page'), sp.click('a[href*="/assinatura/escolher?plano=free"]:visible >> nth=0')]);
  await ap.waitForLoadState('networkidle');
  const u = new URL(ap.url()); R.app_chegada = ap.url().replace(APP, '');
  R.chegou_com = { ttclid: !!(await ctx.cookies(APP)).find(k => k.name === 'planet_ttclid'), utm: u.search.includes('utm_campaign') || 'via redirecionamento' };
  // ---------- aplicativo: consentimento compartilhado ----------
  await ap.goto(`${APP}/conta/cadastro`, { waitUntil: 'networkidle' });
  R.app_aviso_repetido = await ap.isVisible('section.medicao-aviso'); R.app_pixel_carregado = (await ap.content()).includes('ads-pixel.js');
  R.app_fila_visita = (await queue(ap)).map(x => x[0]);
  // ---------- cadastro ----------
  const email = `funil-${Date.now()}@example.com`;
  await ap.fill('input[name="email"]', email); await ap.fill('input[name="password"]', 'senha-de-teste-123456');
  await Promise.all([ap.waitForNavigation(), ap.click('form[action="/conta/cadastro"] button.btn-primary')]);
  await ap.waitForLoadState('networkidle'); await ap.waitForTimeout(400);
  R.cadastro_navegador = (await queue(ap)).filter(x => x[0] === 'track').map(x => [x[1], x[3] && x[3].event_id]);
  R.cadastro_servidor = events().filter(e => e.event === 'CompleteRegistration').map(e => [e.event_id, !!e.user.ttclid, e.user.ttp, !!e.user.email && e.user.email.length]);
  // ---------- início do checkout ----------
  await ap.goto(`${APP}/assinatura`, { waitUntil: 'networkidle' });
  await ap.evaluate(() => { const f = document.createElement('form'); f.method = 'post'; f.action = '/assinatura/checkout';
    f.setAttribute('data-ads-value', '19.9'); f.setAttribute('data-ads-currency', 'BRL');
    f.innerHTML = '<input type="hidden" name="price" value="1">'; document.body.appendChild(f);
    f.addEventListener('submit', () => sessionStorage.setItem('fila', JSON.stringify((window.ttq || []).filter(x => Array.isArray(x)))));
    f.requestSubmit(); });
  await ap.waitForURL(/checkout=simulado/); await ap.waitForTimeout(600);
  R.checkout_navegador = JSON.parse(await ap.evaluate(() => sessionStorage.getItem('fila'))).filter(x => x[1] === 'InitiateCheckout').map(x => [x[3].event_id, x[2].value, x[2].currency]);
  R.checkout_servidor = events().filter(e => e.event === 'InitiateCheckout').map(e => [e.event_id, !!e.user.ttclid]);
  // ---------- pagamento confirmado ----------
  const owner = Number(R.cadastro_servidor[0][0].slice(4));
  const ev = { id: 'evt_e2e_1', type: 'invoice.paid', data: { object: { id: 'in_e2eFunil1', account: owner, amount_paid: 1990 } } };
  const stripeLike = await request.newContext({ extraHTTPHeaders: { Host: 'app.meuqi.localhost:8000' } });  // sem cookies, como o processador
  for (let i = 0; i < 3; i++) { const r = await stripeLike.post('http://127.0.0.1:8000/api/stripe/webhook', { data: ev }); R['webhook_' + i] = r.status(); await ap.waitForTimeout(700); }
  R.compra_servidor = events().filter(e => e.event === 'CompletePayment').map(e => [e.event_id, e.properties.value, e.properties.currency, !!e.user.ttclid]);
  const ids = events().map(e => e.event_id); R.duplicados = ids.filter((x, i) => ids.indexOf(x) !== i);
  await ap.screenshot({ path: `${OUT}/funil-app.png` });
  await ctx.close();
  // ---------- recusar na página de vendas ----------
  const before = events().length;
  const ctx2 = await b.newContext(); const c2 = { n: 0 }; await setup(ctx2, c2); const p2 = await ctx2.newPage();
  await p2.goto(`${PAGE}/?ttclid=E2EclickRefuse01`, { waitUntil: 'networkidle' }); await p2.click('[data-c="reject"]');
  await p2.goto(`${APP}/conta/cadastro`, { waitUntil: 'networkidle' });
  R.recusa = { aviso_no_app: await p2.isVisible('section.medicao-aviso'), pixel_no_app: (await p2.content()).includes('ads-pixel.js'), requisicoes_pixel: c2.n };
  await p2.fill('input[name="email"]', `recusa-${Date.now()}@example.com`); await p2.fill('input[name="password"]', 'senha-de-teste-123456');
  await Promise.all([p2.waitForNavigation(), p2.click('form[action="/conta/cadastro"] button.btn-primary')]); await p2.waitForTimeout(500);
  R.recusa.eventos_servidor_novos = events().length - before;
  console.log(JSON.stringify(R, null, 1)); await b.close();
})().catch(e => { console.error(e); process.exit(1); });
