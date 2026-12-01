const assert = require('node:assert/strict');
const puppeteer = require("puppeteer-core");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
// All writes are intercepted below and handled by an in-memory fixture.
const base = new URL(process.env.DELIVERY_CENTER_BASE_URL || "http://127.0.0.1:3150").origin;
const pages = process.env.DELIVERY_CENTER_ARTIFACTS || path.join(os.tmpdir(), "fomizero-delivery-center");
fs.mkdirSync(pages, { recursive: true });
const address = {street:'Rua José Pereira Gurge', number:'30', neighborhood:'Bujari'};
const record = (id, name, other = {}) => ({
  id, daily_order_number:id, cliente_nome:name, cliente_telefone:'11999999999', delivery_address:address,
  status:'READY', ready_at:'2026-12-01T12:00:00Z', ...other
});
async function fixture(browser, connected = true) {
  const page = await browser.newPage();
  const own = [record(8,'Gabriel'),record(9,'Carla'), record(10,'Maria',{status:'OUT_FOR_DELIVERY',tracking_token:'fixture-map',assigned_delivery_user_name:'João'})];
  if (connected) own.push(record(6,'Ana',{ifood_on_demand:true}),record(7,'Lucas',{ifood_on_demand:true}));
  const events = [];
  const errors = [];
  let rejectQuote = true;
  await page.setViewport({width:1440,height:900});
  await page.setBypassServiceWorker(true);
  await page.evaluateOnNewDocument(() => { delete Navigator.prototype.serviceWorker; });
  await page.setRequestInterception(true);
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => {
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method();
    function send(data,status = 200) { return request.respond({status,contentType:'application/json',body:JSON.stringify(data)}); }
    if (url.origin !== base) return request.abort();
    if (path === '/api/admin/auth/me') return send({id:1,tenant_id:21,active:true,name:'Gabriel',role:'owner'});
    if (path === '/api/admin/billing/access') return send({managed:false,active:true,features:{}});
    if (path === '/api/delivery/orders') return send(own);
    if (path === '/api/admin/store/integrations/ifood') return send(connected ? {environment:'test',connection_status:'configured'} : {connection_status:'unlinked'});
    if (path === '/api/admin/ifood-orders/deliveries') return send({enabled:connected,deliveries:connected ? [
      {order_id:'market-8',display_id:'8',state:'DISPATCHED',driver_assigned:true,can_track:true},
      {order_id:'market-11',display_id:'11',state:'CONCLUDED'},
      {order_id:'market-12',display_id:'12',state:'CANCELLED'},
    ] : []});
    if (path === '/api/admin/ifood-orders/market-8/tracking') return send({tracking:{latitude:-9.8,longitude:-67.9}});
    if (path.endsWith('/eta')) return send({remaining_seconds:120,status:'ARRIVING'});
    if (path === '/api/admin/ifood-on-demand/6') return send({shipment:{status:'concluded'}});
    if (path === '/api/admin/ifood-on-demand/7') return send({shipment:{status:'in_route',tracking_url:'https://meupedido.ifood.com.br/test-7'}});
    if (path === '/api/admin/ifood-on-demand/8') return send({shipment:{status:'requested'}});
    if (path === '/api/admin/ifood-on-demand/8/quote') {
      events.push(path);
      if (rejectQuote) { rejectQuote=false; return send({detail:'Sem disponibilidade para o endereço.'},409); }
      return send({quote_id:'quote-id',expires_at:'2099-01-01T00:00:00Z',price:12.99,minimum_seconds:1500,maximum_seconds:2100});
    }
    if (path === '/api/admin/ifood-on-demand/8/request' && method === 'POST') {
      events.push(path);
      assert.deepEqual(JSON.parse(request.postData()),{quote_id:'quote-id'});
      own[0].ifood_on_demand = true;
      return send({status:'requested'},202);
    }
    if (path === '/api/orders/9/start-delivery' && method === 'PATCH') {
      events.push(path);
      own[1].status='OUT_FOR_DELIVERY';
      return setTimeout(() => { void send({status:'OUT_FOR_DELIVERY'}); },300);
    }
    if (path.startsWith('/api/')) return method === 'GET' ? send({}) : send({detail:'Escrita inesperada no teste'}, 500);
    return request.continue();
  });
  await page.goto(base + '/admin/21/delivery', {waitUntil:'domcontentloaded',timeout:60000});
  await page.waitForFunction(() => document.body.innerText.includes('Aguardando despacho'), {timeout:60000});
  return {page,events,errors,own};
}
async function clickText(target, text) {
  const button = await target.waitForSelector('button::-p-text(' + text + ')');
  await button.click();
}
async function findCard(page, id) {
  const nodes = await page.$$('h3');
  for (const heading of nodes) {
    if ((await heading.evaluate((el) => el.textContent)) === 'Pedido #' + id) return heading.evaluateHandle((el) => el.closest('article') ?? el.parentElement.parentElement.parentElement.parentElement);
  }
  throw new Error('Card não encontrado: ' + id);
}
(async () => {
  const profile = fs.mkdtempSync(path.join(pages, "chrome-"));
  let browser;
  try {
    browser = await puppeteer.launch({
      executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
      userDataDir: profile,
      args: ["--no-sandbox"],
    });
    const {page,events,errors,own} = await fixture(browser);
    await page.waitForFunction(() => document.body.innerText.includes('Ambiente de teste') && document.body.innerText.includes('Acompanhar no iFood'));
    await page.evaluate(async () => {
      await document.fonts.ready;
      await Promise.race([Promise.all([...document.images].map(image => image.decode().catch(() => {}))),new Promise(resolve=>setTimeout(resolve, 1500))]);
    });
    for (const [width,height] of [[1920,1080],[1440,900],[1366,768],[1280,720],[1024,768],[768,900],[390,844]]) {
      await page.setViewport({width,height});
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Overflow em ' + width);
      if ([1440,390].includes(width)) await page.screenshot({path:pages+'/central-entregas-'+width+'.jpg',quality:81,fullPage:true});
    }
    await page.setViewport({width:1440,height:900});
    await clickText(page,'Todas as entregas');
    await page.waitForFunction(() => document.body.innerText.includes('Cancelado'));
    await clickText(page,'Concluídas');
    await page.waitForFunction(() => document.body.innerText.includes('Status do pedido: Pronto para entrega') && document.body.innerText.includes('Pedido #11'));
    assert.ok(!await page.evaluate(() => document.body.innerText.includes('Iniciar entrega')));
    await clickText(page,'Entregas ativas');
    await page.type('input[type=search]','joao');
    await page.waitForFunction(() => document.body.innerText.includes('Pedido #10') && !document.body.innerText.includes('Pedido #9'));
    await page.$eval('input[type=search]', element=>element.focus());
    await page.keyboard.down('Control'); await page.keyboard.press('a'); await page.keyboard.up('Control'); await page.keyboard.press('Backspace');
    await page.select('select[aria-label="Modalidade logística"]','ifood');
    await page.waitForFunction(() => !document.body.innerText.includes('Pedido #9'));
    await clickText(page,'Acompanhar entregador');
    await page.waitForSelector('a[href*="google.com/maps"]');
    await page.select('select[aria-label="Modalidade logística"]','all');
    const native = await findCard(page,9);
    await clickText(native,'Iniciar entrega');
    await page.waitForFunction(() => document.body.innerText.includes('Iniciando'));
    assert.equal(events.filter(path=>path.includes('start-delivery')).length,1);
    await page.waitForFunction(() => !document.body.innerText.includes('Iniciando'));
    await page.type('input[type=search]','Gabriel');
    const quoted = await findCard(page,8);
    await clickText(quoted,'Cotar entrega pelo iFood');
    await page.waitForFunction(() => document.body.innerText.includes('Sem disponibilidade'));
    await clickText(quoted,'Cotar entrega pelo iFood');
    await page.waitForFunction(() => document.body.innerText.includes('12,99'));
    await clickText(quoted,'Confirmar contratação');
    await page.waitForFunction(() => document.body.innerText.includes('Solicitação recebida pelo iFood'));
    assert.equal(events.filter(path=>path.endsWith('/request')).length,1);
    assert.equal(errors.length,0, errors.join('\n'));
    await page.$eval("input[type=search]", el => el.focus());
    await page.keyboard.down("Control"); await page.keyboard.press("a"); await page.keyboard.up("Control"); await page.keyboard.press("Backspace");
    own[2].assigned_delivery_user_name = "Renata";
    await page.waitForFunction(() => document.body.innerText.includes("Renata"), {timeout:15000});
    const unlinked = await fixture(browser, false);
    await unlinked.page.waitForFunction(() =>
      document.body.innerText.includes("Consulte a configuração em Integração iFood")
      && document.body.innerText.includes("Iniciar entrega")
      && !document.body.innerText.includes("Cotar entrega pelo iFood"),
    );
    console.log('Chromium: 7 resoluções; filtros, conclusão, rastreio, despacho próprio, cotação e contratação com API simulada.');
  } finally {
    await browser?.close();
    fs.rmSync(profile, { recursive: true, force: true });
  }
})().catch(error => { console.error(error); process.exitCode=1; });
