// Checks in a real browser that the view can be moved. Usage: node viewer_smoke.mjs http://127.0.0.1:8000/
import assert from "node:assert/strict";
import { chromium } from "playwright";

const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
const page = await browser.newPage({ viewport: { width: 800, height: 500 } });
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
try {
  await page.goto(`${process.argv[2]}?still`);
  await page.waitForFunction("window.drawAt", null, { timeout: 60000 });
  const draw = async (n = 45) => { for (let i = 0; i < n; i++) await page.evaluate("drawAt(300)"); };
  const target = () => page.evaluate("viewState().target");
  const position = () => page.evaluate("viewState().position");
  const far = (a, b) => Math.hypot(...a.map((v, i) => v - b[i]));
  const drag = async (button) => {
    await page.mouse.move(300, 280);
    await page.mouse.down({ button });
    await page.mouse.move(440, 280, { steps: 4 });
    await page.mouse.up({ button });
    await draw();
  };
  await draw();
  let from = await target();
  await drag("left");
  assert.ok(far(from, await target()) > 100, "dragging moves over the map");
  from = await position();
  await drag("right");
  assert.ok(far(from, await position()) > 100, "right-dragging turns the view");
  from = await target();
  await page.keyboard.down("w");
  await draw();
  await page.keyboard.up("w");
  assert.ok(far(from, await target()) > 50, "W moves forward");
  from = await target();
  await draw();
  assert.ok(far(from, await target()) < 1, "the view stops when the key is released");
  await page.evaluate("drawAt(300, 0, 'cockpit')");
  assert.equal(await page.getAttribute("#cockpit", "aria-pressed"), "true");
  await page.keyboard.press("Escape");
  from = await target();
  await drag("left");
  assert.ok(far(from, await target()) > 5, "the view moves again after the cockpit");
  assert.deepEqual(errors, []);
  console.log("Viewer smoke test passed");
} finally {
  await browser.close();
}
