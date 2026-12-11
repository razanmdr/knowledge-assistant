import { expect, test } from "@playwright/test";
import { CONFIG, USERS, doc, json, signedIn } from "./fixtures.js";

const DOCS_BY_TOKEN = {
  "Bearer token-lena": [doc("gehaltsbaender-2026.md", 2, "hr"), doc("it-faq.md", 2)],
  "Bearer token-anna": [doc("gehaltsbaender-2026.md", 2, "hr"), doc("it-faq.md", 2)],
  "Bearer token-gast": [doc("it-faq.md", 2)],
};

async function mockDocuments(page) {
  await page.route("**/api/documents", (route) => {
    const docs = DOCS_BY_TOKEN[route.request().headers()["authorization"]];
    return docs ? route.fulfill(json(docs)) : route.fulfill(json({ detail: "Please sign in" }, 401));
  });
}

test("sign in with username and password", async ({ page }) => {
  await page.route("**/api/config", (route) => route.fulfill(json(CONFIG)));
  await mockDocuments(page);
  let sent;
  await page.route("**/api/login", (route) => {
    sent = route.request().postDataJSON();
    return route.fulfill(json({ token: "token-anna", user: USERS.anna }));
  });

  await page.goto("/");
  await expect(page.getByText("Demo accounts: lena, anna – password demo")).toBeVisible();
  await page.getByLabel("Username").fill("anna");
  await page.getByLabel("Password").fill("demo");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page.getByTestId("user-name")).toHaveText("Anna Becker");
  await expect(page.locator(".doc-list li").first().locator(".badge.restricted")).toHaveText("HR");
  expect(sent).toEqual({ username: "anna", password: "demo" });
});

test("wrong password shows the error", async ({ page }) => {
  await page.route("**/api/config", (route) => route.fulfill(json(CONFIG)));
  await page.route("**/api/login", (route) => route.fulfill(json({ detail: "Wrong username or password" }, 401)));

  await page.goto("/");
  await page.getByLabel("Username").fill("anna");
  await page.getByLabel("Password").fill("nope");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page.getByRole("alert")).toHaveText("Wrong username or password");
});

test("admins can re-index, other users cannot", async ({ page }) => {
  await signedIn(page, "gast");
  await mockDocuments(page);
  await page.goto("/");

  await expect(page.getByTestId("stats")).toHaveText("1 documents · 2 chunks");
  await expect(page.getByRole("button", { name: "Re-index" })).toHaveCount(0);
});

test("sign out returns to the login screen and forgets the session", async ({ page }) => {
  await signedIn(page, "lena");
  await mockDocuments(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Sign out" }).click();

  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});

test("an expired session sends the user back to the login", async ({ page }) => {
  await page.route("**/api/config", (route) => route.fulfill(json(CONFIG)));
  await page.addInitScript(() => {
    localStorage.setItem("knowledge-assistant.session", JSON.stringify({ token: "expired", user: { id: "x", name: "X", department: "", roles: [] } }));
  });
  await mockDocuments(page);

  await page.goto("/");

  await expect(page.getByText("Your session has ended. Please sign in again.")).toBeVisible();
});

test("each user has their own chat history", async ({ page }) => {
  await signedIn(page, "lena");
  await mockDocuments(page);
  await page.route("**/api/ask/stream", (route) =>
    route.fulfill({ status: 200, contentType: "text/event-stream", body: 'data: {"type":"done","answer":"ok","sources":[]}\n\n' }),
  );
  await page.route("**/api/login", (route) => route.fulfill(json({ token: "token-anna", user: USERS.anna })));

  await page.goto("/");
  await page.getByLabel("Question").fill("Admin question");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByTestId("msg-assistant")).toHaveText("ok");

  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByLabel("Username").fill("anna");
  await page.getByLabel("Password").fill("demo");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page.getByRole("heading", { name: "How can I help?" })).toBeVisible();
  await expect(page.getByTestId("msg-user")).toHaveCount(0);
});
