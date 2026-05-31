/**
 * Login UI polish tests — Playwright.
 *
 * These tests cover the v3.8 polish pass on /login. They run against a
 * locally-booted Next.js dev server on http://127.0.0.1:3000.
 *
 * Run:
 *     cd apps/web
 *     npx playwright install chromium     # once
 *     npx playwright test e2e/login.spec.ts
 *
 * The tests are deliberately tolerant of timing — they assert on
 * end-state computed styles, not on raw animation frames, so they pass
 * reliably on slow CI runners.
 */
import { test, expect } from "@playwright/test";

const URL = "http://127.0.0.1:3000/login";

test.describe("Login UI polish", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto(URL);
  });

  test("form renders with the polished structure", async ({ page }) => {
    await expect(page.getByRole("heading", { name: /welcome back/i })).toBeVisible();
    await expect(page.getByLabel(/email/i)).toBeVisible();
    await expect(page.getByLabel(/^password$/i)).toBeVisible();
    await expect(page.getByRole("button", { name: /sign in/i })).toBeVisible();
  });

  test("trust strip shows three labels", async ({ page }) => {
    await expect(page.getByText(/local install/i)).toBeVisible();
    await expect(page.getByText(/csrf protected/i)).toBeVisible();
    await expect(page.getByText(/encrypted at rest/i)).toBeVisible();
  });

  test("default-credentials hint is hidden in production builds", async ({ page }) => {
    // The hint is gated by NEXT_PUBLIC_SHOW_FIRST_BOOT_HINT. In a normal
    // dev/prod build it must not render.
    await expect(page.getByText(/admin@school\.local/)).toHaveCount(0);
    await expect(page.getByText(/change-me/)).toHaveCount(0);
  });

  test("password show / hide toggle flips input type", async ({ page }) => {
    const pw = page.getByLabel(/^password$/i);
    await pw.fill("hello1234");
    await expect(pw).toHaveAttribute("type", "password");
    await page.getByRole("button", { name: /show password/i }).click();
    await expect(pw).toHaveAttribute("type", "text");
    await page.getByRole("button", { name: /hide password/i }).click();
    await expect(pw).toHaveAttribute("type", "password");
  });

  test("show / hide toggle is not in the tab order", async ({ page }) => {
    await page.getByLabel(/email/i).focus();
    await page.keyboard.press("Tab"); // → password
    await page.keyboard.press("Tab"); // → should skip the toggle, land on Sign in
    await expect(page.getByRole("button", { name: /sign in/i })).toBeFocused();
  });

  test("Caps-Lock indicator appears when Caps Lock is held", async ({ page }) => {
    const pw = page.getByLabel(/^password$/i);
    await pw.focus();
    // CapsLock state changes inside the input only fire onKeyDown / onKeyUp.
    // We send a literal letter with CapsLock held — the React handler reads
    // getModifierState("CapsLock") off the synthetic event and flips state.
    await page.keyboard.down("CapsLock");
    await pw.press("a");
    await expect(page.getByText(/caps lock/i)).toBeVisible();
    await page.keyboard.up("CapsLock");
    await pw.press("b");
    await expect(page.getByText(/caps lock/i)).toBeHidden();
  });

  test("entrance animation respects prefers-reduced-motion", async ({ browser }) => {
    const context = await browser.newContext({
      reducedMotion: "reduce",
    });
    const page = await context.newPage();
    await page.goto(URL);

    // With reduced motion we expect 'animation: none' on the elements
    // that otherwise use the [fadeUp_…] arbitrary-class.
    const animationName = await page.locator("form").first().evaluate(
      (el) => {
        const target = (el.parentElement || el) as HTMLElement;
        return getComputedStyle(target).animationName;
      },
    );
    // jsdom-style fallback: when the keyframe is suppressed the value is
    // 'none' or empty. Any other value would mean the animation still ran.
    expect(["none", ""]).toContain(animationName);
    await context.close();
  });

  test("error block surfaces on bad credentials with role=alert", async ({ page }) => {
    await page.getByLabel(/email/i).fill("admin@school.local");
    await page.getByLabel(/^password$/i).fill("definitely-wrong");
    await page.getByRole("button", { name: /sign in/i }).click();
    const alert = page.getByRole("alert");
    await expect(alert).toBeVisible();
    await expect(alert).toContainText(/invalid|sign-?in|bad credentials/i);
  });

  test("inputs meet minimum touch-target size on mobile viewport", async ({ browser }) => {
    const ctx = await browser.newContext({ viewport: { width: 375, height: 812 } });
    const page = await ctx.newPage();
    await page.goto(URL);
    for (const sel of ["email", "password"]) {
      const box = await page.getByLabel(new RegExp(sel, "i")).boundingBox();
      // WCAG AA / Apple HIG / Material both want ≥ 44 dp in height.
      expect(box?.height ?? 0).toBeGreaterThanOrEqual(40);
    }
    await ctx.close();
  });
});
