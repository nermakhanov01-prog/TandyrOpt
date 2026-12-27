import fs from 'node:fs';
import path from 'node:path';
import { chromium } from 'playwright-core';

const BASE_URL = process.env.BASE_URL || 'http://tandyr-frontend:3000';
const BACKEND_URL = process.env.BACKEND_URL || 'http://tandyr-backend:8000';
const SCREENSHOT_DIR = process.env.SCREENSHOT_DIR || '/evidence/screenshots';
const CHROMIUM_PATH = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH || undefined;

fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });

async function main() {
  const report = {
    baseUrl: BASE_URL,
    timestamp: new Date().toISOString(),
    checks: [],
    consoleErrors: [],
    pageErrors: [],
    screenshots: [],
  };

  const browser = await chromium.launch({
    headless: true,
    executablePath: CHROMIUM_PATH,
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu'],
  });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();

  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      report.consoleErrors.push({ url: page.url(), text: msg.text() });
    }
  });
  page.on('pageerror', (err) => {
    report.pageErrors.push({ url: page.url(), text: err.message });
  });

  // 1. Login as HAN-NAN Owner
  await page.goto(`${BASE_URL}/login`, { waitUntil: 'networkidle' });
  await page.fill('input[type="email"], input[name="email"]', 'owner@han-nan.kz');
  await page.fill('input[type="password"], input[name="password"]', 'HanNanOwner123!');
  await page.click('button[type="submit"]');
  await page.waitForURL('**/admin**', { timeout: 15000 });
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(800);

  const dashShot = path.join(SCREENSHOT_DIR, '01_admin_dashboard_1440.png');
  await page.screenshot({ path: dashShot, fullPage: true });
  report.screenshots.push(path.basename(dashShot));
  report.checks.push({ name: 'owner_login_and_dashboard', status: 'PASS', url: page.url() });

  // 2. Visit key admin views and verify clean render & zero overflow
  const adminRoutes = [
    { path: '/admin/orders', shot: '02_admin_orders_1440.png' },
    { path: '/admin/customers', shot: '03_admin_customers_1440.png' },
    { path: '/admin/production', shot: '04_admin_production_1440.png' },
    { path: '/admin/payments', shot: null },
    { path: '/admin/debts', shot: '05_admin_debts_1440.png' },
    { path: '/admin/reports', shot: '06_admin_reports_1440.png' },
    { path: '/admin/staff', shot: null },
    { path: '/admin/audit', shot: null },
  ];

  for (const r of adminRoutes) {
    await page.goto(`${BASE_URL}${r.path}`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(500);
    const overflow = await page.evaluate(() => {
      return document.documentElement.scrollWidth > document.documentElement.clientWidth + 2;
    });
    if (r.shot) {
      const p = path.join(SCREENSHOT_DIR, r.shot);
      await page.screenshot({ path: p, fullPage: true });
      report.screenshots.push(path.basename(p));
    }
    report.checks.push({
      name: `admin_route_${r.path.replace(/\W+/g, '_')}`,
      status: overflow ? 'FAIL_OVERFLOW' : 'PASS',
      overflow,
    });
  }

  // 3. Issue a real personal link for a HAN-NAN customer via API and test Mobile /order/[token] at 320px & 768px
  const loginRes = await fetch(`${BACKEND_URL}/v1/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      tenant_slug: 'han-nan',
      email: 'owner@han-nan.kz',
      password: 'HanNanOwner123!',
    }),
  });
  const loginData = await loginRes.json();
  const setCookies = loginRes.headers.getSetCookie ? loginRes.headers.getSetCookie() : [loginRes.headers.get('set-cookie') || ''];
  const cookieHeader = setCookies.map((c) => c.split(';')[0]).filter(Boolean).join('; ');
  const csrf = loginData.csrf_token;

  const custRes = await fetch(`${BACKEND_URL}/v1/admin/customers`, {
    headers: { Cookie: cookieHeader },
  });
  const customers = await custRes.json();
  const firstCustomer = customers[0];

  if (firstCustomer) {
    const linkRes = await fetch(`${BACKEND_URL}/v1/admin/customers/${firstCustomer.id}/access-link`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Cookie: cookieHeader,
        'X-CSRF-Token': csrf,
      },
      body: JSON.stringify({ expires_in_days: 7 }),
    });
    const linkData = await linkRes.json();
    const rawToken = linkData.raw_token;

    // Mobile 320px customer order portal
    const mobileCtx = await browser.newContext({ viewport: { width: 320, height: 740 } });
    const mobilePage = await mobileCtx.newPage();
    mobilePage.on('console', (msg) => {
      if (msg.type() === 'error') {
        report.consoleErrors.push({ url: mobilePage.url(), text: msg.text() });
      }
    });
    mobilePage.on('pageerror', (err) => {
      report.pageErrors.push({ url: mobilePage.url(), text: err.message });
    });

    await mobilePage.goto(`${BASE_URL}/order/${rawToken}`, { waitUntil: 'networkidle' });
    await mobilePage.waitForURL('**/order', { timeout: 15000 });
    await mobilePage.waitForLoadState('networkidle');
    await mobilePage.waitForTimeout(800);

    const mobileOverflow = await mobilePage.evaluate(() => {
      return document.documentElement.scrollWidth > document.documentElement.clientWidth + 2;
    });
    const mobShot = path.join(SCREENSHOT_DIR, '07_customer_order_320px.png');
    await mobilePage.screenshot({ path: mobShot, fullPage: true });
    report.screenshots.push(path.basename(mobShot));
    report.checks.push({
      name: 'customer_mobile_order_320px',
      status: mobileOverflow ? 'FAIL_OVERFLOW' : 'PASS',
      overflow: mobileOverflow,
      shop: firstCustomer.shop_name,
    });

    // Tablet 768px check on /order
    await mobilePage.setViewportSize({ width: 768, height: 1024 });
    await mobilePage.waitForTimeout(400);
    const tabletOverflow = await mobilePage.evaluate(() => {
      return document.documentElement.scrollWidth > document.documentElement.clientWidth + 2;
    });
    const tabShot = path.join(SCREENSHOT_DIR, '08_customer_order_768px.png');
    await mobilePage.screenshot({ path: tabShot, fullPage: true });
    report.screenshots.push(path.basename(tabShot));
    report.checks.push({
      name: 'customer_tablet_order_768px',
      status: tabletOverflow ? 'FAIL_OVERFLOW' : 'PASS',
      overflow: tabletOverflow,
    });
    await mobileCtx.close();
  }

  // 4. Tablet 768px & Mobile 320px check on /admin dashboard
  await page.setViewportSize({ width: 768, height: 1024 });
  await page.goto(`${BASE_URL}/admin`, { waitUntil: 'networkidle' });
  await page.waitForTimeout(500);
  const adminTabOverflow = await page.evaluate(() => {
    return document.documentElement.scrollWidth > document.documentElement.clientWidth + 2;
  });
  report.checks.push({
    name: 'admin_dashboard_tablet_768px',
    status: adminTabOverflow ? 'FAIL_OVERFLOW' : 'PASS',
    overflow: adminTabOverflow,
  });

  await browser.close();

  const failed = report.checks.filter((c) => c.status !== 'PASS');
  console.log(JSON.stringify(report, null, 2));
  if (failed.length > 0 || report.pageErrors.length > 0) {
    process.exit(1);
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
