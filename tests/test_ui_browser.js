"use strict";

const assert = require("assert");
const fs = require("fs");
const path = require("path");
const {chromium} = require("playwright");

const root = path.join(__dirname, "..");
const baseHtml = fs.readFileSync(path.join(root, "static", "index.html"), "utf8")
  .replace('<link rel="stylesheet" href="/styles.css">', "")
  .replace('<script src="/app.js"></script>', "");
const css = fs.readFileSync(path.join(root, "static", "styles.css"), "utf8");
const app = fs.readFileSync(path.join(root, "static", "app.js"), "utf8");
const html = baseHtml.replace("</head>", `<style>${css}</style></head>`);

const item = {
  id: 1,
  platform: "youtube",
  external_id: "BROWSERQA01",
  url: "https://www.youtube.com/watch?v=BROWSERQA01",
  thumbnail_url: "https://i.ytimg.com/vi/BROWSERQA01/hqdefault.jpg",
  title: "Pauta de teste no navegador",
  channel: "Canal QA",
  status: "inbox",
  updated_at: "v1",
  published_at: "2026-08-04T00:00:00Z",
  duration_seconds: 90,
  views: 0,
  views_per_day: 0,
  priority_score: 50,
  decision_notes: "",
};

(async () => {
  const browser = await chromium.launch({channel: "msedge", headless: true});
  const page = await browser.newPage();
  try {
    await page.setContent(html);
    await page.evaluate((seed) => {
      window.__qa = {item: seed, patchCalls: 0, deferPatch: false, resolvePatch: null};
      window.fetch = async (route, options = {}) => {
        const pathname = String(route);
        const json = (value, status = 200) => new Response(JSON.stringify(value), {
          status,
          headers: {"Content-Type": "application/json"},
        });
        if (options.method === "PATCH") {
          window.__qa.patchCalls += 1;
          const body = JSON.parse(options.body);
          const updated = {...window.__qa.item, ...body, updated_at: `v${window.__qa.patchCalls + 1}`};
          delete updated.expected_updated_at;
          if (window.__qa.deferPatch) {
            return new Promise((resolve) => {
              window.__qa.resolvePatch = () => {
                window.__qa.item = updated;
                resolve(json(updated));
              };
            });
          }
          window.__qa.item = updated;
          return json(updated);
        }
        if (pathname === "/api/items") return json([window.__qa.item]);
        if (pathname === "/api/stats") return json({counts: {inbox: 1}, last_check: null});
        if (pathname === "/api/sources") return json([]);
        if (pathname === "/api/events") return json([]);
        return json({});
      };
    }, item);
    await page.addScriptTag({content: app});
    await page.waitForFunction(() => state.items.length === 1);
    await page.evaluate(() => switchView("kanban"));
    await page.waitForSelector(".content-card");

    assert.strictEqual(await page.locator("#detail-drawer").getAttribute("aria-hidden"), "true");
    assert.strictEqual(await page.locator("#detail-drawer").evaluate((node) => node.inert), true, "drawer fechado deve ser inert");
    assert.strictEqual(await page.locator("#detail-drawer").evaluate((node) => getComputedStyle(node).visibility), "hidden");

    const approve = page.locator('.content-card [data-action="to:approved"]');
    await approve.focus();
    await approve.press("Enter");
    await page.waitForFunction(() => window.__qa.patchCalls === 1);
    assert.strictEqual(await page.locator("#detail-drawer").evaluate((node) => node.classList.contains("open")), false, "Enter no botão não deve abrir drawer");

    const card = page.locator(".content-card").first();
    await card.focus();
    await card.press("Enter");
    await page.waitForFunction(() => document.activeElement?.id === "drawer-notes");
    assert.strictEqual(await page.locator("#app-shell").evaluate((node) => node.inert), true);

    await page.evaluate(() => refresh());
    assert.strictEqual(await page.evaluate(() => document.activeElement?.id), "drawer-notes", "refresh deve preservar foco interno");
    await page.locator("#drawer-close").click();
    await page.waitForTimeout(100);
    const restored = await page.evaluate(() => ({
      isCard: document.activeElement?.classList.contains("content-card"),
      active: `${document.activeElement?.tagName || ""}#${document.activeElement?.id || ""}.${document.activeElement?.className || ""}`,
      shellInert: document.querySelector("#app-shell").inert,
      cards: document.querySelectorAll(".content-card").length,
    }));
    assert.strictEqual(restored.isCard, true, `fechar deve restaurar card recriado: ${JSON.stringify(restored)}`);
    assert.strictEqual(await page.locator("#detail-drawer").evaluate((node) => node.inert), true);

    await page.locator(".content-card").first().focus();
    await page.locator(".content-card").first().press("Enter");
    await page.locator("#drawer-notes").fill("nota enviada");
    await page.evaluate(() => { window.__qa.deferPatch = true; });
    await page.locator("#save-notes").click();
    await page.waitForFunction(() => document.querySelector("#drawer-notes")?.disabled === true);
    const before = await page.locator("#drawer-notes").inputValue();
    await page.keyboard.type(" texto posterior");
    assert.strictEqual(await page.locator("#drawer-notes").inputValue(), before, "UI bloqueia edição durante PATCH");
    assert.strictEqual(await page.locator("#save-notes").isDisabled(), true);
    await page.evaluate(() => window.__qa.resolvePatch());
    await page.waitForFunction(() => document.querySelector("#drawer-notes")?.disabled === false);
  } finally {
    await browser.close();
  }
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
