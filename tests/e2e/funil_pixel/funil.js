const { chromium, request } = require('playwright');
const fs = require('fs');
const LOG = process.env.LOG, OUT = process.env.OUT;
const PAGE = 'http://planet.meuqi.localhost:8765', APP = 'http://app.meuqi.localhost:8000';
const SDK = `document.cookie="_ttp=TTPe2eBrowser0001; Max-Age=3600; Path=/; Domain=meuqi.localhost";`;
const SDK_FB = `document.cookie="_fbp=fb.1.1700000000000.1234567890; Max-Age=3600; Path=/; Domain=meuqi.localhost";`;
async function setup(ctx, counter) {
  counter.fb = 0;
  await ctx.route('**/connect.facebook.net/**', r => { counter.fb++; r.fulfill({ contentType: 'text/javascript', body: SDK_FB }); });
  await ctx.route('**/analytics.tiktok.com/**', r => { counter.n++; r.fulfill({ contentType: 'text/javascript', body: SDK }); });
  await ctx.route('**/config.js', async r => {
    if (!r.request().url().startsWith(PAGE)) return r.continue();
    let t = fs.readFileSync('' + require('path').resolve(__dirname, '../../..') + '/pagina-vendas/site/config.js', 'utf8');
    t = t.replace('enabled: false, cookieDomain: "meuqi.ia.br"', 'enabled: true, cookieDomain: "meuqi.localhost"')
         .replace('meta: { id: "1466684915624965", enabled: false }', 'meta: { id: "1466684915624965", enabled: true }')
         .replace('appUrl: "https://app-planet.meuqi.ia.br"', `appUrl: "${APP}"`);
    r.fulfill({ contentType: 'text/javascript', body: t });
  });
}
const queue = p => p.evaluate(() => (window.ttq || []).filter(x => Array.isArray(x)).map(x => JSON.parse(JSON.stringify(x))));
const lines = () => fs.existsSync(LOG) ? fs.readFileSync(LOG, 'utf8').trim().split('\n').filter(Boolean).map(l => JSON.parse(l).data[0]) : [];
const events = () => lines().filter(e => e.event);            // TikTok Events API
const metaEvents = () => lines().filter(e => e.event_name);   // Meta Conversions API
const fq = p => p.evaluate(() => (window.fbq && window.fbq.queue || []).map(a => JSON.parse(JSON.stringify(Array.from(a)))));
const signup = async (p) => {
  await p.fill('input[name="email"]', `funil-${Date.now()}-${Math.random().toString(36).slice(2, 7)}@example.com`);
  await p.fill('input[name="password"]', 'senha-de-teste-123456');
  await Promise.all([p.waitForNavigation(), p.click('form[action^="/conta/cadastro"] button.btn-primary')]);
  await p.waitForLoadState('networkidle'); await p.waitForTimeout(400);
};
(async () => {
  const b = await chromium.launch(); const R = {};
  // ---------- A: visitante que aceita nas Preferências de privacidade (rodapé) ----------
  const ctx = await b.newContext({ viewport: { width: 1280, height: 860 } }); const c = { n: 0 }; await setup(ctx, c);
  const sp = await ctx.newPage();
  await sp.goto(`${PAGE}/?ttclid=E2EclickID000001&utm_source=tiktok&utm_medium=paid&utm_campaign=lancamento`, { waitUntil: 'networkidle' });
  R.vendas_sem_banner = (await sp.locator('.ads-bar, [data-c="accept"]').count()) === 0;
  R.vendas_pixel_sem_consentimento = c.n;
  R.vendas_meta_sem_consentimento = c.fb;
  R.vendas_link_rodape = [await sp.getAttribute('#foot-ads', 'href'), await sp.textContent('#foot-ads')];
  const [pref] = await Promise.all([ctx.waitForEvent('page'), sp.click('#foot-ads')]);
  await pref.waitForLoadState('networkidle');
  R.preferencias = await pref.locator('h2').allTextContents();
  await Promise.all([pref.waitForNavigation(), pref.click('form[action="/publicidade"] button[value="accept"]')]);
  R.cookie_consentimento = (await ctx.cookies()).filter(k => k.name === 'planet_ads_consent').map(k => k.domain + '=' + k.value.split('.')[0]);
  await pref.close();
  await sp.reload({ waitUntil: 'networkidle' }); await sp.waitForTimeout(300);
  R.vendas_pixel_depois_do_aceite = (await queue(sp)).map(x => x[0]);
  await sp.locator('#planos').scrollIntoViewIfNeeded(); await sp.waitForTimeout(600);
  R.vendas_meta = (await fq(sp)).filter(x => x[0] === 'track').map(x => x[1]);
  R.vendas_meta_requisicoes = c.fb;
  const [ap] = await Promise.all([ctx.waitForEvent('page'), sp.click('a[href*="/assinatura/escolher?plano=free"]:visible >> nth=0')]);
  await ap.waitForLoadState('networkidle');
  R.app_chegada = ap.url().replace(APP, '');
  R.cadastro_sem_caixa_nem_aviso = (await ap.locator('input[name="publicidade"], form[action="/publicidade"], .medicao-aviso').count()) === 0;
  await signup(ap);
  R.cadastro_navegador = (await queue(ap)).filter(x => x[0] === 'track').map(x => [x[1], x[3] && x[3].event_id]);
  R.cadastro_navegador_meta = (await fq(ap)).filter(x => x[0] === 'track').map(x => [x[1], x[3] && x[3].eventID]);
  R.cadastro_servidor_meta = metaEvents().filter(e => e.event_name === 'CompleteRegistration').map(e => [e.event_id, e.action_source, !!e.user_data.fbp, /^fb\.1\.\d+\./.test(e.user_data.fbc || ''), e.user_data.em[0].length, JSON.stringify(e).includes('@')]);
  R.cadastro_servidor = events().filter(e => e.event === 'CompleteRegistration').map(e => [e.event_id, e.user.ttclid, !!e.user.email && e.user.email.length]);
  // ---------- início do checkout ----------
  await ap.goto(`${APP}/assinatura`, { waitUntil: 'networkidle' });
  R.planos_meta = (await fq(ap)).filter(x => x[0] === 'track').map(x => x[1]);
  await ap.evaluate(() => { const f = document.createElement('form'); f.method = 'post'; f.action = '/assinatura/checkout';
    f.setAttribute('data-ads-value', '19.9'); f.setAttribute('data-ads-currency', 'BRL');
    f.innerHTML = '<input type="hidden" name="price" value="1">'; document.body.appendChild(f);
    f.addEventListener('submit', () => { sessionStorage.setItem('fila', JSON.stringify((window.ttq || []).filter(x => Array.isArray(x))));
      sessionStorage.setItem('fila_meta', JSON.stringify((window.fbq.queue || []).map(a => Array.from(a)))); });
    f.requestSubmit(); });
  await ap.waitForURL(/checkout=simulado/); await ap.waitForTimeout(600);
  R.checkout_navegador = JSON.parse(await ap.evaluate(() => sessionStorage.getItem('fila'))).filter(x => x[1] === 'InitiateCheckout').map(x => [x[3].event_id, x[2].value, x[2].currency]);
  R.checkout_navegador_meta = JSON.parse(await ap.evaluate(() => sessionStorage.getItem('fila_meta'))).filter(x => x[1] === 'InitiateCheckout').map(x => [x[3].eventID, x[2].value, x[2].currency]);
  R.checkout_servidor_meta = metaEvents().filter(e => e.event_name === 'InitiateCheckout').map(e => [e.event_id, e.action_source]);
  R.checkout_servidor = events().filter(e => e.event === 'InitiateCheckout').map(e => [e.event_id, !!e.user.ttclid, !!e.user.ttp]);
  // ---------- pagamento confirmado ----------
  const owner = Number(R.cadastro_servidor[0][0].slice(4));
  const ev = { id: 'evt_e2e_1', type: 'invoice.paid', data: { object: { id: 'in_e2eFunil1', account: owner, amount_paid: 1990 } } };
  const stripeLike = await request.newContext({ extraHTTPHeaders: { Host: 'app.meuqi.localhost:8000' } });  // sem cookies, como o processador
  for (let i = 0; i < 3; i++) { const r = await stripeLike.post('http://127.0.0.1:8000/api/stripe/webhook', { data: ev }); R['webhook_' + i] = r.status(); await ap.waitForTimeout(700); }
  R.compra_servidor = events().filter(e => e.event === 'CompletePayment').map(e => [e.event_id, e.properties.value, e.properties.currency, !!e.user.ttclid]);
  R.compra_servidor_meta = metaEvents().filter(e => e.event_name === 'Purchase').map(e => [e.event_id, e.custom_data.value, e.custom_data.currency, e.action_source]);
  R.compra_no_navegador = (await fq(ap)).some(x => x[1] === 'Purchase');
  const ids = events().map(e => e.event_id); R.duplicados = ids.filter((x, i) => ids.indexOf(x) !== i);
  const idsMeta = metaEvents().map(e => e.event_id); R.duplicados_meta = idsMeta.filter((x, i) => idsMeta.indexOf(x) !== i);
  await ap.screenshot({ path: `${OUT}/funil-app.png` });
  // ---------- retirada nas preferências (rodapé) ----------
  await ap.goto(`${APP}/preferencias-privacidade`, { waitUntil: 'networkidle' });
  await Promise.all([ap.waitForNavigation(), ap.click('button[value="reject"]')]);
  const n0 = c.n, m0 = c.fb; await sp.reload({ waitUntil: 'networkidle' }); await sp.waitForTimeout(300);
  R.retirada = { pixel_na_pagina: c.n - n0, ttp: (await ctx.cookies()).some(k => k.name === '_ttp'), ttclid: (await ctx.cookies()).some(k => k.name === 'planet_ttclid'),
    fbp: (await ctx.cookies()).some(k => k.name === '_fbp'), fbc: (await ctx.cookies()).some(k => k.name === '_fbc'), fbclid: (await ctx.cookies()).some(k => k.name === 'planet_fbclid'),
    meta_na_pagina: c.fb - m0 };
  await ctx.close();
  // ---------- B: visitante que não escolhe nada ----------
  const before = events().length, beforeMeta = metaEvents().length;
  const ctx2 = await b.newContext({ viewport: { width: 390, height: 844 } }); const c2 = { n: 0 }; await setup(ctx2, c2); const p2 = await ctx2.newPage();
  await p2.goto(`${PAGE}/?ttclid=E2EclickRefuse01`, { waitUntil: 'networkidle' });
  await p2.goto(`${APP}/assinatura/escolher?plano=free&ttclid=E2EclickRefuse01`, { waitUntil: 'networkidle' });
  await p2.screenshot({ path: `${OUT}/cadastro-390.png`, fullPage: true });
  R.sem_escolha_telas = {};
  for (const path of ['/conta/cadastro', '/conta/entrar', '/instalar']) {
    await p2.goto(`${APP}${path}?ttclid=E2EclickRefuse01`, { waitUntil: 'networkidle' });
    R.sem_escolha_telas[path] = await p2.locator('input[name="publicidade"], form[action="/publicidade"], .medicao-aviso').count();
  }
  await p2.goto(`${APP}/assinatura/escolher?plano=free&ttclid=E2EclickRefuse01`, { waitUntil: 'networkidle' });
  await signup(p2);
  await p2.goto(`${PAGE}/`, { waitUntil: 'networkidle' });
  R.sem_escolha = { requisicoes_pixel: c2.n, requisicoes_meta: c2.fb, eventos_servidor_novos: events().length - before, eventos_meta_novos: metaEvents().length - beforeMeta,
    cookies: (await ctx2.cookies()).map(k => k.name).filter(n => /ads|ttclid|ttp|fb/.test(n)) };
  console.log(JSON.stringify(R, null, 1)); await b.close();
})().catch(e => { console.error(e); process.exit(1); });
