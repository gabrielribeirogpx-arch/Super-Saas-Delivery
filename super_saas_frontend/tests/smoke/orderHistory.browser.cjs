// Local fixtures only: no live API, customer data, messages or payments.
const puppeteer = require('puppeteer-core');
const assert = require('node:assert/strict');
const channels = ["public_menu", "own_store", "pdv", "ifood", "99food", "wazza_mcp", "unknown", null];
const base = process.env.ORDER_HISTORY_TEST_BASE_URL || 'http://127.0.0.1:3044';
(async () => {
  const browser = await puppeteer.launch({ executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium', headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  try {
    for (const width of [320, 390, 1366]) {
      const page = await browser.newPage();
      await page.setViewport({ width, height: 900 });
      await page.setBypassServiceWorker(true);
      await page.evaluateOnNewDocument(() => { delete Navigator.prototype.serviceWorker; });
      const reads = [], errors = [];
      let legacyReads = 0, overviewReads = 0;
      page.on('pageerror', error => errors.push(error.message));
      await page.setRequestInterception(true);
      page.on('request', async request => {
        const url = new URL(request.url());
        const send = (status, data) => request.respond({ status, contentType: 'application/json', body: JSON.stringify(data) });
        if (url.pathname === '/api/admin/auth/me') return send(200, { id: 1, tenant_id: 1, name: 'Owner', role: 'owner', active: true });
        if (url.pathname === '/api/admin/ifood-orders') return send(200, {
          enabled: true, confirmation_available: true, pilot: false,
          orders: ['42', '123456789012'].map(displayId => ({
            order_id: 'fixture-' + displayId, display_id: displayId, order_type: 'TAKEOUT',
            total: 15, items: [], payment: [], state: 'CONFIRMED',
            confirmation_pending: false, can_confirm: false, created_at: '2026-10-23T12:00:00Z',
          })),
        });
        if (url.pathname === '/api/admin/billing/access') return send(200, { managed: false, active: true, features: {} });
        if (url.pathname === '/api/orders/1') { legacyReads++; return send(500, {}); }
        if (url.pathname === '/api/orders/1/overview') {
          overviewReads++;
          return send(200, { total: 24, summary: { today: 24, pending: 10, preparing: 5, delivering: 4, completed: 5 }, payments: ['PIX', 'DINHEIRO'], deliveries: ['ENTREGA', 'RETIRADA'] });
        }
        if (url.pathname === '/api/orders/1/search') {
          reads.push(Object.fromEntries(url.searchParams));
          await new Promise(resolve => setTimeout(resolve, 300));
          const filtered = Boolean(url.searchParams.get('customer'));
          const number = Number(url.searchParams.get('page'));
          const items = Array.from({ length: filtered ? 1 : 8 }, (_, i) => {
            const id = filtered ? 1 : 25 - (number - 1) * 8 - i;
            return { id, ...(filtered ? {} : { channel: channels[i] }), tenant_id: 1, daily_order_number: id === 24 ? 123456789012 : id, cliente_nome: filtered ? 'Cliente antigo' : `Cliente ${id}`, cliente_telefone: '11999999999', itens: 'Item sintético', endereco: '', tipo_entrega: 'RETIRADA', forma_pagamento: i === 1 ? 'native_pix' : 'PIX', status: 'RECEBIDO', total_cents: 1500, valor_total: 1500, created_at: '2026-10-23T12:00:00Z' };
          });
          return send(200, { items, total: filtered ? 1 : 24, page: number, page_size: 8 });
        }
        if (url.pathname.startsWith('/api/')) return send(200, []);
        if (!['localhost', '127.0.0.1'].includes(url.hostname)) return request.abort();
        return request.continue();
      });
      await page.goto(base + '/orders', { waitUntil: 'domcontentloaded', timeout: 60000 });
      await page.waitForFunction(() => document.body.innerText.includes('1–8') && document.body.innerText.includes('de 24 pedidos'));
      const bag = 'img[alt="Cardápio público"]';
      const ifood = 'table[aria-label="Lista de pedidos iFood"] img[alt="iFood"]';
      await page.waitForFunction((bag, ifood) => [bag, ifood].every(selector => {
        const visible = [...document.querySelectorAll(selector)].filter(icon => icon.getClientRects().length);
        return visible.length === 2 && visible.every(icon => icon.complete && icon.naturalWidth > 0);
      }), {}, bag, ifood);
      const badges = await page.$$eval(`${bag}, ${ifood}`, icons => icons
        .filter(icon => icon.getClientRects().length)
        .map(icon => {
          const badge = icon.parentElement;
          const number = badge.previousElementSibling;
          const bounds = badge.getBoundingClientRect();
          const label = number.getBoundingClientRect();
          const cell = badge.closest('td')?.getBoundingClientRect();
          const header = badge.closest('.min-w-0');
          const status = !cell && header?.nextElementSibling?.getBoundingClientRect();
          const css = getComputedStyle(badge);
          return {
            provider: icon.alt,
            number: number.textContent.trim(),
            asset: icon.getAttribute('src'),
            x: bounds.left,
            width: bounds.width,
            height: bounds.height,
            chrome: [css.paddingInlineStart, css.paddingBlockStart, css.borderWidth, css.borderRadius, css.borderColor, css.backgroundColor],
            inline: bounds.left >= label.right - 1 && Math.abs((bounds.top + bounds.bottom) - (label.top + label.bottom)) <= 2,
            fits: (!cell || bounds.right <= cell.right + 1) && (!status || bounds.right <= status.left + 1),
          };
        }));
      const publicOrders = badges.filter(badge => badge.provider === 'Cardápio público');
      const ifoodOrders = badges.filter(badge => badge.provider === 'iFood');
      const label = width < 1024 ? 'Pedido ' : '';
      assert.deepEqual(publicOrders.map(order => order.number), [25, 123456789012].map(id => label + '#' + id));
      assert(publicOrders.every(order => order.asset === '/brand/fomizero-simbolo.svg'));
      assert.equal(ifoodOrders.length, 2);
      const reference = ifoodOrders[0];
      for (const badge of badges) {
        assert.ok(badge.inline && badge.fits, JSON.stringify(badge));
        assert.deepEqual(badge.chrome, reference.chrome);
        assert.ok(Math.abs(badge.width - reference.width) <= 1 && Math.abs(badge.height - reference.height) <= 1,
          JSON.stringify({ badge, reference }));
        if (width >= 1024) assert.ok(Math.abs(badge.x - reference.x) <= 1, JSON.stringify({ badge, reference }));
      }
      if (width >= 1024) assert.match(await page.$eval('table:not([aria-label]) tbody tr td', cell => cell.textContent), /ID 25/);
      console.log(`Origem a ${width}px: ${JSON.stringify(badges.map(({ provider, x, width, height }) => ({ provider, x, width, height })))}`);
      if (width < 1024) {
        const numberTops = await page.$$eval('.admin-summary-strip > div p:nth-of-type(2)', elements =>
          elements.map(element => Math.round(element.getBoundingClientRect().top)));
        assert.equal(numberTops.length, 5);
        assert.ok(Math.max(...numberTops) - Math.min(...numberTops) <= 1, `Summary numbers must align: ${numberTops}`);
      }
      if (width >= 1024) {
        assert.equal(await page.$eval('table [title="Pix direto da loja"]', label => label.textContent.trim()), 'Pix');
        assert.equal(await page.$eval('table [title="Pix online"]', label => label.textContent.trim()), 'Pix online');
        await page.$eval('table button[aria-label="Enviar mensagem pelo WhatsApp"]', button => button.scrollIntoView({ block: 'nearest' }));
        const sizes = await page.$eval('table button[aria-label="Enviar mensagem pelo WhatsApp"]', button => {
          const icon = button.querySelector('svg').getBoundingClientRect();
          const bounds = button.getBoundingClientRect();
          const cell = button.closest('td').getBoundingClientRect();
          const actions = button.parentElement.querySelector('button[aria-label="Abrir ações do pedido"]').getBoundingClientRect();
          // Desktop admin zoom scales rendered bounds, so compare layout sizes in CSS pixels.
          const zoom = button.currentCSSZoom || 1;
          const cssPixels = value => Math.round(value / zoom);
          return {
            width: cssPixels(bounds.width),
            height: cssPixels(bounds.height),
            iconWidth: cssPixels(icon.width),
            gap: cssPixels(actions.left - bounds.right),
            contained: bounds.left >= cell.left && actions.right <= cell.right,
          };
        });
        assert.deepEqual(sizes, { width: 40, height: 40, iconWidth: 20, gap: 6, contained: true });
        await page.click('table button[aria-label="Abrir ações do pedido"]');
        assert.equal(await page.$eval('a[href="/api/orders/25/ticket"]', link => link.textContent.trim()), 'Etiqueta (PDF)');
        await page.click('table button[aria-label="Abrir ações do pedido"]');
      }
      await page.click('button[aria-label="Próxima página"]');
      await page.waitForFunction(() => document.body.innerText.includes('9–16'));
      assert.equal(overviewReads, 1);
      if (width < 1024) await page.click('.admin-orders-filters > summary');
      const input = 'input[placeholder="Buscar cliente"]';
      await page.type(input, 'Cliente antigo', { delay: 20 });
      await page.waitForFunction(() => document.body.innerText.includes('de 1 pedidos'));
      assert.equal(await page.$eval(input, el => el === document.activeElement), true);
      assert.equal((await page.$$(bag)).length, 0);
      assert(reads.some(read => read.page === '2' && read.page_size === '8'));
      assert(reads.some(read => read.page === '1' && read.customer === 'Cliente antigo'));
      assert.equal(legacyReads, 0);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
      assert.equal(overflow, false);
      assert.deepEqual(errors, []);
      console.log('PASS paginated order history at ' + width + 'px');
      await page.close();
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
