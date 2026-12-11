import { expect, test } from "@playwright/test";
import { USERS, doc, json } from "./fixtures.js";

const DOCS_BY_USER = {
  lena: [doc("gehaltsbaender-2026.md", 2, "hr"), doc("it-faq.md", 2)],
  anna: [doc("gehaltsbaender-2026.md", 2, "hr"), doc("it-faq.md", 2)],
  guest: [doc("it-faq.md", 2)],
};

test.beforeEach(async ({ page }) => {
  await page.route("**/api/users", (route) => route.fulfill(json(USERS)));
  await page.route("**/api/documents", (route) => {
    const user = route.request().headers()["x-user"];
    return route.fulfill(json(DOCS_BY_USER[user] ?? []));
  });
});

test("defaults to the admin and shows restricted documents with a role badge", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByLabel("User")).toHaveValue("lena");
  await expect(page.locator(".doc-list li").first()).toContainText("gehaltsbaender-2026.md");
  await expect(page.locator(".doc-list li").first().locator(".badge.restricted")).toHaveText("HR");
  await expect(page.getByRole("button", { name: "Re-index" })).toBeVisible();
});

test("switching user changes visible documents and hides admin actions", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("User").selectOption("guest");

  await expect(page.getByTestId("stats")).toHaveText("1 documents · 2 chunks");
  await expect(page.getByRole("button", { name: "Re-index" })).toHaveCount(0);
});

test("questions are sent with the selected user", async ({ page }) => {
  let sentUser = null;
  await page.route("**/api/ask", (route) => {
    sentUser = route.request().headers()["x-user"];
    return route.fulfill(json({ answer: "ok", sources: [] }));
  });

  await page.goto("/");
  await page.getByLabel("User").selectOption("anna");
  await page.getByLabel("Question").fill("Gehaltsband E3?");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByTestId("msg-assistant")).toHaveText("ok");
  expect(sentUser).toBe("anna");
});

test("each user has their own chat history", async ({ page }) => {
  await page.route("**/api/ask", (route) => route.fulfill(json({ answer: "ok", sources: [] })));

  await page.goto("/");
  await page.getByLabel("Question").fill("Admin question");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByTestId("msg-assistant")).toHaveText("ok");

  await page.getByLabel("User").selectOption("anna");
  await expect(page.getByRole("heading", { name: "How can I help?" })).toBeVisible();

  await page.getByLabel("User").selectOption("lena");
  await expect(page.getByTestId("msg-user")).toHaveText("Admin question");
});
