const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const puppeteer = require('puppeteer-core');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const ts = require('typescript');
const root = path.resolve(__dirname, '..');
const originalLoad = Module._load;
const stub = () => null;
// Isolate the renderer from checkout/PWA integrations; use its real markup and CSS.
Module._load = function(request, parent, isMain) {
  if (request.endsWith('.module.css')) return { __esModule: true, default: new Proxy({}, { get: (_, key) => key }) };
  if (request === 'next/image') return { __esModule: true, default: ({ fill, priority, ...props }) => React.createElement('img', props) };
  if (request.startsWith('@/components/') && !request.includes('PublicMenuPage')) {
    return new Proxy({ default: stub }, { get: (obj, key) => obj[key] || stub });
  }
  if (request.startsWith('@/lib/')) request = path.join(root, request.slice(2)) + '.ts';
  return originalLoad.call(this, request, parent, isMain);
};
for (const extension of ['.ts', '.tsx']) {
  require.extensions[extension] = (module, filename) => module._compile(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
  }).outputText, filename);
}
const { PublicMenuPage } = require('../components/PublicMenu/PublicMenuPage.tsx');
const { ItemDetailSheet } = require('../components/ItemDetailSheet/index.tsx');
Module._load = originalLoad;
const menu = {
  slug: 'loja', tenant_id: 1, tenant: { name: 'Sabores da Casa com um nome bem longo', estimated_prep_time: '25-40 min' },
  public_settings: { theme: 'white', primary_color: '#dc2626' },
  categories: [{ id: 1, name: 'Categoria com nome longo', items: [{ id: 1, name: 'Hambúrguer da Casa', description: 'Uma descrição longa '.repeat(15), price_cents: 2990, featured: true }] }],
  items_without_category: [],
};
const render = (value = menu, props = {}) => renderToStaticMarkup(React.createElement(PublicMenuPage, { menu: value, ...props }));
test('public and administrative preview share PublicMenuPage', () => {
  const publicSource = fs.readFileSync(path.join(root, 'components/storefront/StorefrontMenuContent.tsx'), 'utf8');
  const previewSource = fs.readFileSync(path.join(root, 'app/storefront-preview-frame/page.tsx'), 'utf8');
  for (const source of [publicSource, previewSource]) {
    assert.match(source, /import \{ PublicMenuPage \} from "@\/components\/PublicMenu\/PublicMenuPage"/);
    assert.match(source, /<PublicMenuPage\s+menu=/);
  }
  const editorSource = fs.readFileSync(path.join(root, 'app/(admin)/storefront-preview/page.tsx'), 'utf8');
  assert.match(editorSource, /<iframe[^>]+src="\/storefront-preview-frame"/);
  assert.match(editorSource, /\[focusMode, setFocusMode\] = useState\(false\)/);
  assert.match(editorSource, /storefront-editor-workspace[^"]*lg:h-full/);
  assert.match(editorSource, /storefront-preview-frame-shell[^\n]*lg:h-full/);
  for (const html of [render(), render(menu, { enableCart: false, forcedTheme: 'white' })]) {
    assert.match(html, /defaultTemplate/);
    assert.match(html, /--premium-accent:#dc2626/);
    assert.match(html, /data-has-cover="false"/);
    assert.match(html, /logoFallback/);
    assert.match(html, /Hambúrguer da Casa/);
    assert.match(html, /Instalar o aplicativo de Sabores da Casa com um nome bem longo/);
  }
});
test('public menu and preview use the same saved colors, typography and layout in both themes', () => {
  const settings = { ...menu.public_settings, secondary_color: '#abcdef', button_radius: 32, font_family: 'Roboto' };
  for (const theme of ['white', 'dark']) {
    const withTheme = { ...menu, public_settings: { ...settings, theme } };
    const publicHtml = render(withTheme);
    const previewHtml = render(withTheme, { enableCart: false, forcedTheme: theme });
    for (const html of [publicHtml, previewHtml]) {
      assert.match(html, /defaultTemplate/);
      assert.match(html, /--premium-accent:#dc2626/);
      assert.match(html, /--badge-special:#abcdef/);
      assert.match(html, /--button-radius:32px/);
      assert.match(html, /--font-display:Roboto/);
      assert.match(html, /Instalar app/);
    }
  }
});
test('custom branding keeps its profile and uploaded assets take priority', () => {
  for (const settings of [{ theme: 'dark', primary_color: '#2563eb' }, { theme: 'white', primary_color: '#123456' }]) {
    const custom = render({ ...menu, public_settings: settings });
    assert.doesNotMatch(custom, /defaultTemplate|logoFallback/);
    assert.match(custom, new RegExp(`--premium-accent:${settings.primary_color}`));
  }
  const html = render({ ...menu, public_settings: { ...menu.public_settings, logo_url: '/logo.png', cover_image_url: '/cover.png' } });
  assert.match(html, /data-has-cover="true"/);
  assert.match(html, /src="\/cover.png"/);
  assert.match(html, /src="\/logo.png"/);
  assert.doesNotMatch(html, /logoFallback/);
});
test('the published menu and editor preview preserve a custom font name', () => {
  const custom = { ...menu, public_settings: { ...menu.public_settings, font_family: 'Minha Fonte' } };
  for (const html of [render(custom), render(custom, { enableCart: false, forcedTheme: 'white' })]) {
    assert.match(html, /--font-display:Minha Fonte/);
  }
});
test('fallback layout fits 320–520px in Chromium even inside a wider desktop page', { skip: !fs.existsSync('/usr/bin/chromium') }, async () => {
  const css = fs.readFileSync(path.join(root, 'styles/menu-tokens.css'), 'utf8') + fs.readFileSync(path.join(root, 'components/PublicMenu/PublicMenu.module.css'), 'utf8');
  const bannerMenu = {
    ...menu,
    categories: [...menu.categories, ...['Burgers', 'Pratos', 'Porções', 'Bebidas', 'Sobremesas'].map((name, index) => ({
      id: index + 2, name, items: [],
    }))],
    public_settings: {
      ...menu.public_settings,
      primary_color: "#f97316",
      storefront_design: { category_icons: {}, banners: [{
        name: 'Oferta', title: 'Oferta do dia', image_only: true, image_url: 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7',
        action: 'coupon', target_id: 7, active: true,
      }] },
      banner_coupon_codes: { 7: 'OFERTA' },
    },
  };
  const variants = [render(), render({ ...menu, categories: [] }), render(bannerMenu, { enableCart: false, forcedTheme: 'white', hideThemeToggle: true })];
  const frames = [320, 360, 390, 430, 520].flatMap(width => variants.map(markup => {
    const content = `<style>*{box-sizing:border-box}body{margin:0}${css}</style>${markup}`;
    return `<iframe width="${width}" height="1200" srcdoc="${content.replaceAll('&', '&amp;').replaceAll('"', '&quot;')}"></iframe>`;
  })).join('');
  const dir = fs.mkdtempSync('/tmp/public-menu-layout-');
  let browser;
  try {
    browser = await puppeteer.launch({
      executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium',
      headless: true, userDataDir: `${dir}/browser`,
      args: ['--no-sandbox', '--disable-dev-shm-usage', '--disable-background-networking'],
      env: { ...process.env, XDG_CACHE_HOME: dir, XDG_CONFIG_HOME: dir },
    });
    const page = await browser.newPage();
    await page.setContent(frames);
    const results = await page.evaluate(() => [...document.querySelectorAll('iframe')].map(f => {
      const d = f.contentDocument;
      const image = d.querySelector('.highlightMedia');
      const thumbnail = d.querySelector('.itemMedia');
      const banner = d.querySelector('.bannerSlide[data-image-only="true"]');
      const categoryButtons = [...d.querySelectorAll('.categoryNav .pill')];
      const categoryGap = categoryButtons.length > 1
        ? categoryButtons[1].getBoundingClientRect().left - categoryButtons[0].getBoundingClientRect().right
        : null;
      const categoryScroller = d.querySelector('.categoryScroll');
      const categoryGutter = categoryScroller.getBoundingClientRect().left;
      categoryScroller.scrollLeft = categoryScroller.scrollWidth;
      const canScrollCategories = categoryScroller.scrollLeft > 0;
      const titleStyle = getComputedStyle(d.querySelector('h1.storeName'));
      return {
        banner: banner ? { ratio: banner.clientWidth / banner.clientHeight, fit: getComputedStyle(banner.querySelector('img')).objectFit } : null,
        categoryGap,
        categoryGutter,
        canScrollCategories,
        width: Number(f.width), scroll: d.documentElement.scrollWidth,
        height: d.querySelector('.hero').getBoundingClientRect().height,
        theme: d.querySelector('main').dataset.theme,
        installVisible: getComputedStyle(d.querySelector('.installSection')).display,
        overlay: getComputedStyle(d.querySelector('.heroOverlay')).display,
        titleFont: titleStyle.fontFamily,
        titleSize: parseFloat(titleStyle.fontSize),
        sectionHeadings: [...d.querySelectorAll('.label, .sectionTitle')].map(heading => ({
          font: getComputedStyle(heading).fontFamily,
          size: parseFloat(getComputedStyle(heading).fontSize),
        })),
        productHeadings: [...d.querySelectorAll('.hName, .itemName')].map(heading => ({
          font: getComputedStyle(heading).fontFamily,
          size: parseFloat(getComputedStyle(heading).fontSize),
        })),
        ratio: image ? image.clientWidth / image.clientHeight : null,
        thumbnailRatio: thumbnail ? thumbnail.clientWidth / thumbnail.clientHeight : null,
      };
    }));
    assert.equal(results.length, 15);
    assert.equal(results.filter(result => result.banner).length, 5);
    for (const { banner } of results.filter(result => result.banner)) {
      assert.ok(Math.abs(banner.ratio - 3) < .04);
      assert.equal(banner.fit, 'contain');
    }
    for (const result of results) {
      assert.ok(result.scroll <= result.width, JSON.stringify(result));
      assert.ok(result.categoryGutter >= 20);
      if (result.banner) assert.ok(result.canScrollCategories);
      assert.equal(result.height, 330);
      assert.equal(result.overlay, 'block');
      assert.match(result.titleFont, /^Inter,/);
      assert.ok(result.titleSize >= 26 && result.titleSize <= 40);
      for (const section of result.sectionHeadings) {
        assert.equal(section.font, result.titleFont);
        assert.ok(section.size >= 20 && section.size < result.titleSize);
      }
      for (const product of result.productHeadings) {
        assert.equal(product.font, result.titleFont);
        assert.equal(product.size, 16);
      }
      assert.notEqual(result.installVisible, 'none');
      if (result.ratio) assert.ok(Math.abs(result.ratio - 1) < .03);
      if (result.categoryGap !== null) assert.equal(result.categoryGap, 8);
      if (result.thumbnailRatio) assert.equal(result.thumbnailRatio, 1);
    }
  } finally {
    if (browser) await browser.close();
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('compact install action appears before categories and store status keeps theme colors', { skip: !fs.existsSync('/usr/bin/chromium') }, async () => {
  const css = fs.readFileSync(path.join(root, 'styles/menu-tokens.css'), 'utf8') + fs.readFileSync(path.join(root, 'components/PublicMenu/PublicMenu.module.css'), 'utf8');
  const variants = [
    { color: '#eab308', theme: 'white', open: 'rgb(220, 252, 231)', closed: 'rgb(255, 228, 230)' },
    { color: '#123456', theme: 'dark', open: 'rgb(35, 56, 36)', closed: 'rgb(72, 41, 45)' },
  ];
  const dir = fs.mkdtempSync('/tmp/public-menu-install-');
  let browser;
  try {
    browser = await puppeteer.launch({
      executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium',
      headless: true, userDataDir: `${dir}/browser`,
      args: ['--no-sandbox', '--disable-dev-shm-usage', '--disable-background-networking'],
      env: { ...process.env, XDG_CACHE_HOME: dir, XDG_CONFIG_HOME: dir },
    });
    const page = await browser.newPage();
    await page.setViewport({ width: 390, height: 844 });
    for (const variant of variants) {
      const markup = render({ ...menu, public_settings: { ...menu.public_settings, primary_color: variant.color, theme: variant.theme } }, { forcedTheme: variant.theme });
      await page.setContent(`<style>*{box-sizing:border-box}body{margin:0}${css}</style>${markup}`);
      const result = await page.evaluate(() => {
        const card = document.querySelector('.installSection');
        const button = card.querySelector('.installButton');
        return {
          background: getComputedStyle(button).backgroundColor,
          tapHeight: button.getBoundingClientRect().height,
          beforeCategories: card.getBoundingClientRect().bottom <= document.querySelector(".categoryNav").getBoundingClientRect().top,
          cardWidth: card.getBoundingClientRect().width,
          buttonWidth: button.getBoundingClientRect().width,
          pageWidth: document.documentElement.scrollWidth,
        };
      });
      assert.equal(result.background, `rgb(${[1, 3, 5].map(offset => parseInt(variant.color.slice(offset, offset + 2), 16)).join(', ')})`);
      assert.ok(result.buttonWidth < result.cardWidth / 2, JSON.stringify(result));
      assert.ok(result.tapHeight >= 44);
      assert.ok(result.beforeCategories);
      assert.ok(result.pageWidth <= 390, JSON.stringify(result));
      assert.equal(await page.$eval('.storeStatus', status => getComputedStyle(status).backgroundColor), variant.open);
      const closed = render({ ...menu, tenant: { ...menu.tenant, is_open: false } }, { forcedTheme: variant.theme });
      await page.setContent(`<style>*{box-sizing:border-box}body{margin:0}${css}</style>${closed}`);
      assert.equal(await page.$eval('.storeStatus', status => getComputedStyle(status).backgroundColor), variant.closed);
    }
    for (const [tone, color] of [['auto', 'rgb(23, 17, 10)'], ['light', 'rgb(255, 255, 255)'], ['dark', 'rgb(23, 17, 10)']]) {
      const iconMenu = { ...menu, public_settings: {
        ...menu.public_settings,
        primary_color: '#ff5900',
        storefront_design: { banners: [], category_icons: {}, action_icon_tone: tone },
      } };
      await page.setContent(`<style>*{box-sizing:border-box}body{margin:0}${css}</style>${render(iconMenu)}`);
      for (const selector of ['.pillActive', '.pillActive svg', '.highlightAdd', '.addBtn', '.installButton']) {
        assert.equal(await page.$eval(selector, element => getComputedStyle(element).color), color);
      }
      const sheetMarkup = renderToStaticMarkup(React.createElement(ItemDetailSheet, {
        item: menu.categories[0].items[0], theme: 'white', onClose() {}, onAddToCart() {},
      }));
      const sheetCss = fs.readFileSync(path.join(root, 'components/ItemDetailSheet/ItemDetailSheet.module.css'), 'utf8');
      await page.setContent(`<style>${css}${sheetCss}</style>${render(iconMenu).replace('</main>', sheetMarkup + '</main>')}`);
      const sheetButton = await page.$eval('.sheet .addButton', button => ({
        color: getComputedStyle(button).color, background: getComputedStyle(button).backgroundColor,
      }));
      assert.deepEqual(sheetButton, { color, background: 'rgb(255, 89, 0)' });
    }
    const coverMenu = { ...menu, public_settings: { ...menu.public_settings, cover_image_url: '/cover.png' } };
    for (const theme of ['white', 'dark']) {
      await page.setContent(`<style>*{box-sizing:border-box}body{margin:0}${css}</style>${render(coverMenu, { forcedTheme: theme })}`);
      assert.equal(await page.$eval('.storeName', node => getComputedStyle(node).color),
        theme === 'white' ? 'rgb(40, 32, 23)' : 'rgb(255, 255, 255)');
      assert.equal(await page.$eval('.storeSlug', node => getComputedStyle(node).color),
        theme === 'white' ? 'rgb(97, 83, 66)' : 'rgb(255, 255, 255)');
    }
    await page.setViewport({ width: 800, height: 844 });
    await page.setContent(`<style>*{box-sizing:border-box}body{margin:0}${css}</style>${render(menu, { forcedTheme: 'white' })}`);
    assert.equal(await page.$eval('.installSection', element => getComputedStyle(element).display), 'none');
  } finally {
    if (browser) await browser.close();
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('a promotion banner requires a public coupon linked to its target', () => {
  const banner = {
    name: 'Oferta do dia',
    title: 'Desconto de hoje',
    image_url: 'https://example.com/banner.webp',
    action: 'coupon',
    target_id: 7,
    active: true,
  };
  const settings = { ...menu.public_settings, storefront_design: { banners: [banner], category_icons: {} } };
  assert.doesNotMatch(render({ ...menu, public_settings: settings }), /Desconto de hoje/);
  const html = render({ ...menu, public_settings: { ...settings, banner_coupon_codes: { 7: 'OFERTA' } } });
  assert.match(html, /Desconto de hoje/);
  assert.match(html, /Usar cupom/);
});
