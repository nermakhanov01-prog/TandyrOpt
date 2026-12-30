// Full business-cycle E2E for TandyrOpt. Run against an isolated stack seeded with seeds.han_nan_seed.
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import { chromium } from 'playwright-core';

const BASE_URL = process.env.BASE_URL || 'http://tandyr-frontend:3000';
const SCREENSHOT_DIR = process.env.SCREENSHOT_DIR || '/evidence/screenshots';
const CHROMIUM_PATH = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH || undefined;

const STAFF = {
  owner: ['owner@han-nan.kz', 'HanNanOwner123!', '/admin'],
  admin: ['admin@han-nan.kz', 'HanNanAdmin123!', '/admin'],
  operator: ['operator@han-nan.kz', 'HanNanOper123!', '/admin'],
  baker: ['baker@han-nan.kz', 'HanNanBaker123!', '/production'],
  driver: ['driver@han-nan.kz', 'HanNanDriver123!', '/driver'],
  accountant: ['accountant@han-nan.kz', 'HanNanAcc123!', '/admin'],
};

fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });

const report = {
  baseUrl: BASE_URL,
  timestamp: new Date().toISOString(),
  steps: [],
  viewports: [],
  consoleErrors: [],
  pageErrors: [],
  httpErrors: [],
  screenshots: [],
};

const cents = (v) => Math.round(Number(v) * 100);
const money = (c) => (c / 100).toFixed(2);
const pages = [];

async function newPage(browser, name, width = 1440, height = 900) {
  const context = await browser.newContext({ viewport: { width, height }, locale: 'ru-RU', timezoneId: 'Asia/Almaty' });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  page.on('console', (m) => {
    if (m.type() === 'error') report.consoleErrors.push({ who: name, url: page.url(), text: m.text() });
  });
  page.on('pageerror', (e) => report.pageErrors.push({ who: name, url: page.url(), text: e.message }));
  page.on('response', (r) => {
    if (r.status() >= 400 && !r.url().endsWith('/favicon.ico')) report.httpErrors.push({ who: name, method: r.request().method(), url: r.url().replace(BASE_URL, ''), status: r.status() });
  });
  pages.push({ name, page });
  return page;
}

async function go(page, route) {
  await page.goto(`${BASE_URL}${route}`, { waitUntil: 'networkidle' });
}

async function api(page, route) {
  const r = await page.request.get(`${BASE_URL}/api${route}`);
  assert.equal(r.status(), 200, `${route}: ${await r.text()}`);
  return r.json();
}

async function shot(page, name) {
  const file = `${String(report.screenshots.length + 1).padStart(2, '0')}_${name}.png`;
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, file), fullPage: true });
  report.screenshots.push(file);
}

async function step(name, fn) {
  const started = Date.now();
  try {
    const detail = await fn();
    report.steps.push({ n: report.steps.length + 1, name, status: 'PASS', ms: Date.now() - started, ...(detail ? { detail } : {}) });
    console.error(`PASS ${name}`);
  } catch (err) {
    report.steps.push({ n: report.steps.length + 1, name, status: 'FAIL', error: String(err.message || err) });
    for (const { name: who, page } of pages) {
      await page.screenshot({ path: path.join(SCREENSHOT_DIR, `FAIL_${who}.png`), fullPage: true }).catch(() => {});
    }
    throw err;
  }
}

async function login(browser, role, width, height) {
  const [email, password, home] = STAFF[role];
  const page = await newPage(browser, role, width, height);
  await go(page, '/login');
  await page.fill('#email', email);
  await page.fill('#password', password);
  await page.click('button[type="submit"]');
  await page.waitForURL((u) => u.pathname === home);
  await page.waitForLoadState('networkidle');
  return page;
}

const btn = (scope, name) => scope.getByRole('button', { name, exact: true });
const dialog = (page) => page.getByRole('dialog');

async function expectNoAlert(page) {
  const alerts = await page.locator('[role="alert"]').allInnerTexts();
  assert.deepEqual(alerts.filter((a) => a.trim()), [], `alert on ${page.url()}`);
}

async function overflow(page) {
  return page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
}

async function waitFor(fn, label, timeout = 15000) {
  const end = Date.now() + timeout;
  let last;
  while (Date.now() < end) {
    last = await fn();
    if (last) return last;
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error(`timeout waiting for ${label}`);
}

async function main() {
  const browser = await chromium.launch({
    headless: true,
    executablePath: CHROMIUM_PATH,
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu'],
  });
  const shop = `E2E Магазин ${Date.now().toString().slice(-6)}`;
  const s = {};
  let exitCode = 0;
  try {
    const owner = await login(browser, 'owner');

    await step('setup: manager creates customer with route and credit limit', async () => {
      await go(owner, '/admin/customers');
      await btn(owner, 'Новый клиент').click();
      const d = dialog(owner);
      await d.getByLabel('Название магазина').fill(shop);
      await d.getByLabel('Контактное лицо').fill('Тест Тестов');
      await d.getByLabel('Телефон').fill('+77015550011');
      await d.getByLabel('Адрес').fill('ул. Абая 10');
      await d.getByLabel('Маршрут по умолчанию').selectOption({ label: 'R1 · Центр' });
      await d.getByLabel('PIN').fill('4321');
      await d.getByLabel('Кредитный лимит (₸)').fill('500000');
      await d.getByLabel('Отсрочка, дней').fill('7');
      await btn(d, 'Сохранить').click();
      await d.waitFor({ state: 'detached' });
      const [c] = await api(owner, `/v1/admin/customers?search=${encodeURIComponent(shop)}`);
      assert.equal(c.shop_name, shop);
      s.customerId = c.id;
      return { customer: shop };
    });

    const customer = await newPage(browser, 'customer', 390, 844);
    await step('personal link opens customer portal', async () => {
      const row = owner.locator('tr', { hasText: shop });
      await btn(row, 'Выдать ссылку').click();
      const link = await dialog(owner).getByLabel('link').inputValue();
      await dialog(owner).getByLabel('Close').click();
      await go(customer, new URL(link).pathname);
      await customer.waitForURL((u) => u.pathname === '/order');
      await customer.getByText(shop).first().waitFor();
      await customer.waitForLoadState('networkidle');
      s.catalog = await api(customer, '/v1/customer/catalog');
      s.product = s.catalog.products.find((p) => p.unit !== 'KG');
      assert.ok(s.product, 'piece product in catalog');
      await shot(customer, 'customer_portal');
    });

    const submitOrder = async () => {
      await btn(customer, 'Далее').click();
      await customer.getByText('Способ оплаты').waitFor();
      await btn(customer, 'Далее').click();
      await btn(customer, 'Подтвердить заказ').click();
      await customer.getByText('Заказ принят!').waitFor();
    };
    const qtyInput = () => customer.getByLabel(s.product.name_ru, { exact: true });

    await step('setup: customer places a first order', async () => {
      await qtyInput().fill(String(Number(s.product.min_order_qty)));
      await qtyInput().blur();
      await submitOrder();
      const [first] = await api(customer, '/v1/customer/orders');
      s.firstOrder = first;
      await customer.getByRole('button', { name: 'Новый заказ', exact: true }).last().click();
    });

    await step('customer repeats previous order', async () => {
      await btn(customer, 'Повторить прошлый заказ').click();
      await waitFor(async () => Number(await qtyInput().inputValue()) === Number(s.firstOrder.items[0].ordered_qty), 'repeated quantity');
    });

    await step('customer edits quantity and submits', async () => {
      const next = Number(s.product.min_order_qty) + 2 * Number(s.product.qty_step);
      await qtyInput().fill(String(next));
      await qtyInput().blur();
      await submitOrder();
      const orders = await api(customer, '/v1/customer/orders');
      s.order = orders.find((o) => o.id !== s.firstOrder.id);
      assert.equal(Number(s.order.items[0].ordered_qty), next);
      assert.equal(s.order.status, 'SUBMITTED');
      await shot(customer, 'customer_order_success');
      return { order: s.order.order_number, total: s.order.total_amount };
    });

    await step('customer edits the submitted order from history', async () => {
      await customer.getByRole('button', { name: 'Мои заказы', exact: true }).last().click();
      const card = customer.locator('div.rounded-2xl', { hasText: s.order.order_number }).last();
      await btn(card, 'Изменить').click();
      await customer.getByText(`Изменение заказа ${s.order.order_number}`).waitFor();
      const next = Number(s.order.items[0].ordered_qty) + Number(s.product.qty_step);
      await qtyInput().fill(String(next));
      await qtyInput().blur();
      await submitOrder();
      s.order = (await api(customer, '/v1/customer/orders')).find((o) => o.id === s.order.id);
      assert.equal(Number(s.order.items[0].ordered_qty), next);
      s.day = s.order.delivery_date;
      return { qty: next, total: s.order.total_amount, delivery_date: s.day };
    });

    const manager = await login(browser, 'admin');
    await step('manager confirms order', async () => {
      await go(manager, '/admin/orders');
      await btn(manager, s.firstOrder.order_number).click();
      await dialog(manager).getByPlaceholder('Причина (обязательна при отмене)').fill('Дубль для E2E');
      await btn(dialog(manager), 'Отменить заказ').click();
      await dialog(manager).getByText('Отменён').first().waitFor();
      await dialog(manager).getByLabel('Close').click();
      await btn(manager, s.order.order_number).click();
      await btn(dialog(manager), '→ Подтверждён').click();
      await btn(dialog(manager), '→ В производстве').waitFor();
      await shot(manager, 'manager_order');
      await dialog(manager).getByLabel('Close').click();
    });

    await step('production plan is generated', async () => {
      await go(manager, '/admin/production');
      await manager.getByLabel('Дата доставки').fill(s.day);
      await btn(manager, 'Сформировать план').click();
      await manager.getByTestId('plan-item').first().waitFor();
      await expectNoAlert(manager);
      const plans = await api(manager, '/v1/admin/production/plans');
      s.plan = plans.find((p) => p.linked_order_ids.includes(s.order.id));
      assert.equal(s.plan.status, 'IN_PROGRESS');
      await shot(manager, 'production_plan');
    });

    const baker = await login(browser, 'baker', 768, 1024);
    await step('baker records output and completes shift', async () => {
      const card = baker.locator('section', { hasText: `Доставка ${s.day}` }).first();
      for (const it of s.plan.items) {
        const item = card.getByTestId('plan-item').filter({ hasText: it.product_sku });
        await item.getByLabel('Выпуск').fill(String(Number(it.planned_qty)));
        await btn(item, 'Партия').click();
        await waitFor(async () => (await item.getByLabel('Выпуск').inputValue()) === '', 'batch saved');
      }
      await shot(baker, 'baker_workspace');
      await btn(card, 'Завершить смену').click();
      await card.getByText('Завершён').waitFor();
      assert.equal((await api(manager, `/v1/admin/orders/${s.order.id}`)).status, 'READY');
    });

    await step('dispatch is created for the route', async () => {
      await go(manager, '/admin/dispatches');
      await manager.getByLabel('Дата', { exact: true }).fill(s.day);
      await manager.getByLabel('Маршрут').selectOption({ label: 'R1 · Центр' });
      await manager.locator('label', { hasText: s.order.order_number }).getByRole('checkbox').check();
      await btn(manager, 'Создать отгрузку (1)').click();
      await manager.getByText('Отгрузка создана').waitFor();
      const [d] = await api(manager, `/v1/admin/dispatches?delivery_date=${s.day}`);
      s.dispatch = d;
      assert.equal(d.orders[0].order_id, s.order.id);
      const pdf = await manager.request.get(`${BASE_URL}/api/v1/admin/dispatches/${d.id}/load-sheet.pdf`);
      assert.equal(pdf.status(), 200);
      assert.equal((await pdf.body()).subarray(0, 4).toString(), '%PDF');
      await shot(manager, 'dispatch');
      return { dispatch: d.dispatch_number };
    });

    const driver = await login(browser, 'driver', 390, 844);
    const stop = () => driver.locator('section.rounded-2xl', { hasText: s.order.order_number });
    await step('driver delivers while offline and the queue syncs', async () => {
      await stop().waitFor();
      assert.match(await stop().getByRole('link', { name: 'Карта' }).getAttribute('href'), /maps/);
      await driver.context().setOffline(true);
      await driver.getByText('Офлайн-режим').waitFor();
      await btn(stop(), 'Отметить доставку').click();
      await btn(dialog(driver), 'Доставлено полностью').click();
      await driver.getByText('Очередь отправки: 1').waitFor();
      await shot(driver, 'driver_offline_queue');
      await driver.context().setOffline(false);
      await driver.getByText('Очередь отправки').waitFor({ state: 'detached' });
      await btn(stop(), 'Наличные').waitFor();
      const o = await api(manager, `/v1/admin/orders/${s.order.id}`);
      assert.equal(o.status, 'DELIVERED');
      s.charged = cents((await api(owner, `/v1/admin/customers/${s.customerId}/balance`)).balance);
      assert.equal(s.charged, cents(o.total_amount));
      return { charged: money(s.charged) };
    });

    await step('driver collects partial cash payment', async () => {
      s.paid = Math.floor(s.charged / 2);
      await btn(stop(), 'Наличные').click();
      await dialog(driver).getByLabel('Сумма наличных, ₸').fill(money(s.paid));
      await btn(dialog(driver), 'Принять наличные').click();
      await stop().getByText('Принято наличными').waitFor();
      const [p] = await api(owner, `/v1/admin/payments?customer_id=${s.customerId}`);
      assert.equal(p.status, 'PENDING');
      s.payment = p;
      assert.equal(cents((await api(owner, `/v1/admin/customers/${s.customerId}/balance`)).balance), s.charged);
      await shot(driver, 'driver_cash');
      return { payment: p.payment_number, amount: p.amount };
    });

    const acc = await login(browser, 'accountant');
    await step('accountant confirms payment and receives cash', async () => {
      await go(acc, '/admin/payments');
      const row = acc.locator('tr', { hasText: s.payment.payment_number });
      await btn(row, 'Подтвердить').click();
      await row.getByText('Подтверждён').waitFor();
      await shot(acc, 'payments');
      await acc.getByRole('tab', { name: 'Касса водителей' }).click();
      await btn(acc, 'Принять кассу').click();
      await btn(dialog(acc), 'Сохранить').click();
      await acc.getByText('Нет несданных наличных').waitFor();
      const o = await api(acc, `/v1/admin/orders/${s.order.id}`);
      assert.equal(o.payment_status, 'PARTIALLY_PAID');
    });

    await step('debt is recalculated', async () => {
      await go(acc, '/admin/debts');
      const row = acc.locator('tr', { hasText: shop });
      await row.waitFor();
      const aging = (await api(acc, '/v1/admin/debts/aging')).find((r) => r.customer_id === s.customerId);
      s.debt = s.charged - s.paid;
      assert.equal(cents(aging.balance), s.debt);
      const shown = (await row.locator('td').nth(1).innerText()).replace(/[^\d,]/g, '').replace(',', '.');
      assert.equal(cents(shown), s.debt);
      await shot(acc, 'debts');
      return { debt: aging.balance };
    });

    await step('return is registered and approved', async () => {
      await go(manager, '/admin/returns');
      await btn(manager, 'Новый возврат').click();
      const d = dialog(manager);
      await d.getByLabel('Клиент').selectOption(s.customerId);
      const [delivery] = await api(manager, `/v1/admin/deliveries?customer_id=${s.customerId}`);
      await d.getByLabel('Поставка').selectOption(delivery.id);
      await d.getByLabel(`${delivery.items[0].product_name} qty`).fill('1');
      await d.getByLabel('Причина').fill('Брак при приёмке');
      await btn(d, 'Оформить возврат').click();
      await d.waitFor({ state: 'detached' });
      const row = manager.locator('tr', { hasText: shop });
      await btn(row, 'Одобрить').click();
      await row.getByText('Одобрен').waitFor();
      const [r] = await api(manager, `/v1/admin/returns?customer_id=${s.customerId}`);
      assert.ok(cents(r.total_credit_amount) > 0);
      s.debt -= cents(r.total_credit_amount);
      assert.equal(cents((await api(owner, `/v1/admin/customers/${s.customerId}/balance`)).balance), s.debt);
      await shot(manager, 'returns');
      return { return: r.return_number, credit: r.total_credit_amount, debt: money(s.debt) };
    });

    await step('ledger adjustment and reversal', async () => {
      await go(acc, '/admin/payments');
      await acc.getByRole('tab', { name: 'Взаиморасчёты' }).click();
      await acc.locator('select').first().selectOption(s.customerId);
      await btn(acc, 'Корректировка').click();
      const d = dialog(acc);
      await d.getByLabel('Сумма, ₸').fill('100');
      await d.getByLabel('Причина').fill('Проверка E2E');
      await btn(d, 'Сохранить').click();
      const row = acc.locator('tr', { hasText: 'Проверка E2E' });
      await btn(row, 'Сторно').click();
      await dialog(acc).getByLabel('Причина').fill('Откат проверки');
      await btn(dialog(acc), 'Сохранить').click();
      await acc.locator('tr', { hasText: 'Откат проверки' }).waitFor();
      assert.equal(cents((await api(acc, `/v1/admin/customers/${s.customerId}/balance`)).balance), s.debt);
      await shot(acc, 'ledger');
    });

    await step('customer sees statement behind PIN', async () => {
      await go(customer, '/order');
      await customer.getByRole('button', { name: 'Мои заказы' }).first().click();
      await btn(customer, 'Баланс и выписка').click();
      await customer.getByLabel('PIN').fill('4321');
      await btn(customer, 'Открыть').click();
      await customer.getByText('Задолженность').waitFor();
      const st = await api(customer, '/v1/customer/statement');
      assert.equal(cents(st.balance), s.debt);
      await shot(customer, 'customer_statement');
    });

    await step('daily report and exports', async () => {
      await go(owner, '/admin/reports');
      await owner.getByLabel('По', { exact: true }).fill(s.day);
      await btn(owner, 'Сформировать').click();
      await owner.locator('table tbody tr').first().waitFor();
      await expectNoAlert(owner);
      for (const fmt of ['xlsx', 'csv', 'pdf']) {
        const href = await owner.getByRole('link', { name: fmt, exact: true }).getAttribute('href');
        const r = await owner.request.get(`${BASE_URL}${href}`);
        assert.equal(r.status(), 200, fmt);
        assert.ok((await r.body()).length > 50, fmt);
      }
      await shot(owner, 'daily_report');
      await owner.getByLabel('Отчёт').selectOption('reconciliation_act');
      assert.ok(await btn(owner, 'Сформировать').isDisabled());
      await owner.getByLabel('Клиент (обязательно)').selectOption(s.customerId);
      await btn(owner, 'Сформировать').click();
      await owner.getByText('Акт сверки ·').waitFor();
      await expectNoAlert(owner);
      await go(owner, '/admin');
      await owner.getByLabel('Дата', { exact: true }).fill(s.day);
      await owner.waitForLoadState('networkidle');
      const dash = await api(owner, `/v1/admin/dashboard?target_date=${s.day}`);
      assert.equal(Number(dash.deliveries_count), 1);
      await shot(owner, 'dashboard');
    });

    await step('manual multi-line order and settings save', async () => {
      await go(manager, '/admin/orders');
      await btn(manager, 'Новый заказ').click();
      const d = dialog(manager);
      await d.getByLabel('Клиент').selectOption(s.customerId);
      const products = await api(manager, '/v1/admin/products');
      await d.getByTestId('order-line').nth(0).getByLabel('Товар').selectOption(products[0].id);
      await btn(d, '+ Позиция').click();
      await d.getByTestId('order-line').nth(1).getByLabel('Товар').selectOption(products[1].id);
      await d.getByLabel('Комментарий').fill('E2E ручной');
      await btn(d, 'Сохранить').click();
      await d.waitFor({ state: 'detached' });
      const manual = (await api(manager, `/v1/admin/orders?customer_id=${s.customerId}`)).find((o) => o.comment === 'E2E ручной');
      assert.equal(manual.items.length, 2);
      await btn(manager, manual.order_number).click();
      await btn(dialog(manager), 'Изменить').click();
      await dialog(manager).getByLabel('Комментарий').fill('E2E изменён');
      await dialog(manager).getByLabel('Причина изменения').fill('Правка E2E');
      await btn(dialog(manager), 'Сохранить').click();
      await dialog(manager).getByText('E2E изменён').waitFor();
      await dialog(manager).getByPlaceholder('Причина (обязательна при отмене)').fill('Проверка завершена');
      await btn(dialog(manager), 'Отменить заказ').click();
      await dialog(manager).getByText('Отменён').first().waitFor();
      await dialog(manager).getByLabel('Close').click();
      await go(owner, '/admin/settings');
      await btn(owner, 'Сохранить').click();
      await owner.getByText('Настройки сохранены').waitFor();
    });

    await step('role-based navigation and locale persistence', async () => {
      const op = await login(browser, 'operator');
      assert.equal(await op.locator('aside a[href="/admin/staff"]').count(), 0);
      assert.equal(await op.locator('aside a[href="/admin/reports"]').count(), 0);
      for (const r of ['/admin/orders', '/admin/customers', '/admin/products', '/admin/pricing', '/admin/production', '/admin/dispatches', '/admin/routes', '/admin/drivers', '/admin/returns', '/admin/payments', '/admin/debts', '/admin/settings']) {
        await go(op, r);
        await expectNoAlert(op);
      }
      for (const r of ['/admin/orders', '/admin/customers', '/admin/products', '/admin/pricing', '/admin/returns', '/admin/settings', '/admin/audit', '/admin/reports']) {
        await go(acc, r);
        await expectNoAlert(acc);
      }
      await go(driver, '/admin');
      await driver.waitForURL((u) => u.pathname === '/driver');
      await btn(op, 'KK').click();
      await op.reload({ waitUntil: 'networkidle' });
      assert.equal(await op.evaluate(() => document.documentElement.lang), 'kk');
      await btn(op, 'RU').click();
      await btn(op, 'Выйти').click();
      await op.waitForURL((u) => u.pathname === '/login');
    });

    await step('responsive layouts 320px–1440px', async () => {
      const adminRoutes = ['', '/orders', '/customers', '/products', '/pricing', '/production', '/dispatches', '/routes', '/drivers', '/returns', '/payments', '/debts', '/reports', '/staff', '/settings', '/audit'].map((r) => `/admin${r}`);
      const targets = [[owner, adminRoutes], [customer, ['/order']], [driver, ['/driver']], [baker, ['/production']]];
      for (const [page, routes] of targets) {
        for (const r of routes) {
          await go(page, r);
          await expectNoAlert(page);
          for (const w of [320, 375, 768, 1024, 1440]) {
            await page.setViewportSize({ width: w, height: 900 });
            const px = await overflow(page);
            report.viewports.push({ route: r, width: w, overflow: px });
          }
        }
      }
      await owner.setViewportSize({ width: 320, height: 740 });
      await go(owner, '/admin');
      await owner.getByLabel('Меню').click();
      await owner.locator('aside a[href="/admin/orders"]').click();
      await owner.waitForURL((u) => u.pathname === '/admin/orders');
      await shot(owner, 'admin_320');
      await customer.setViewportSize({ width: 320, height: 740 });
      await go(customer, '/order');
      await shot(customer, 'customer_320');
      const bad = report.viewports.filter((v) => v.overflow > 2);
      assert.deepEqual(bad, [], 'horizontal overflow');
      return { checked: report.viewports.length };
    });

    await step('no page errors or unexpected HTTP failures', async () => {
      assert.deepEqual(report.pageErrors, []);
      assert.deepEqual(report.httpErrors, []);
    });
  } catch (err) {
    console.error(err);
    exitCode = 1;
  } finally {
    await browser.close();
    report.status = exitCode ? 'FAIL' : 'PASS';
    console.log(JSON.stringify(report, null, 2));
  }
  process.exit(exitCode);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
