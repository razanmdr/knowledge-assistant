import { expect, test } from "@playwright/test";
import { answer, doc, json, signedIn, sse } from "./fixtures.js";

const DOCS = [doc("handbook.pdf", 7, "public", true), doc("it-faq.md", 2), doc("nl-200-datasheet.md", 3)];

test.beforeEach(async ({ page }) => {
  await signedIn(page);
  await page.route("**/api/documents", (route) => route.fulfill(json(DOCS)));
});

test("lists indexed documents in the sidebar", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("stats")).toHaveText("3 documents · 12 chunks");
  await expect(page.locator(".doc-list li")).toHaveText(["PDFhandbook.pdfIMG", "MDit-faq.md", "MDnl-200-datasheet.md"]);
});

test("streams the answer and then shows the sources", async ({ page }) => {
  let body;
  await page.route("**/api/ask/stream", (route) => {
    body = route.request().postDataJSON();
    return route.fulfill(
      answer("The warranty is 24 months [1].", [
        { source: "nl-200-datasheet.md", page: null, score: 0.82, excerpt: "Warranty: 24 months", kind: "text", access: "public" },
        { source: "handbook.pdf", page: 4, score: 0.61, excerpt: "General terms", kind: "ocr", access: "hr" },
      ]),
    );
  });

  await page.goto("/");
  await page.getByLabel("Question").fill("What is the warranty?");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByTestId("msg-user")).toHaveText("What is the warranty?");
  const reply = page.getByTestId("msg-assistant");
  await expect(reply).toContainText("The warranty is 24 months [1].");
  await reply.getByText("2 sources").click();
  await expect(reply).toContainText("handbook.pdf, p. 4 OCRHR");
  await expect(reply).toContainText("82% match");
  expect(body).toEqual({ question: "What is the warranty?" });
});

test("sends the token with every request", async ({ page }) => {
  let auth;
  await page.route("**/api/ask/stream", (route) => {
    auth = route.request().headers()["authorization"];
    return route.fulfill(answer("ok"));
  });
  await page.goto("/");
  await page.getByRole("button", { name: "How do I request VPN access?" }).click();
  await expect(page.getByTestId("msg-assistant")).toHaveText("ok");
  expect(auth).toBe("Bearer token-lena");
});

test("renders markdown in answers", async ({ page }) => {
  await page.route("**/api/ask/stream", (route) => route.fulfill(answer("Steps:\n\n1. **Anlieferung:** check\n2. **Prüfung:** measure")));
  await page.goto("/");
  await page.getByLabel("Question").fill("Ablauf?");
  await page.getByRole("button", { name: "Send" }).click();

  const reply = page.getByTestId("msg-assistant");
  await expect(reply.locator("ol > li")).toHaveCount(2);
  await expect(reply.locator("strong").first()).toHaveText("Anlieferung:");
  await expect(reply).not.toContainText("**");
});

test("example questions come from the dataset config", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".example")).toHaveText(["How do I request VPN access?", "What is the warranty?"]);
});

test("shows the error event when the model is down", async ({ page }) => {
  await page.route("**/api/ask/stream", (route) =>
    route.fulfill(sse([{ type: "error", detail: "Language model is not reachable. Is Ollama running?" }])),
  );
  await page.goto("/");
  await page.getByLabel("Question").fill("Anything");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByRole("alert")).toHaveText("Language model is not reachable. Is Ollama running?");
  await expect(page.getByTestId("msg-assistant")).toHaveCount(0);
});

test("send button is disabled for an empty question", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Send" })).toBeDisabled();
  await page.getByLabel("Question").fill("   ");
  await expect(page.getByRole("button", { name: "Send" })).toBeDisabled();
});

test("re-index refreshes the document list", async ({ page }) => {
  let docs = [];
  await page.route("**/api/documents", (route) => route.fulfill(json(docs)));
  await page.route("**/api/ingest", (route) => {
    docs = DOCS;
    return route.fulfill(json({ documents: 3, chunks: 12 }));
  });

  await page.goto("/");
  await expect(page.getByText("Nothing indexed yet")).toBeVisible();
  await page.getByRole("button", { name: "Re-index" }).click();
  await expect(page.getByTestId("stats")).toHaveText("3 documents · 12 chunks");
});

test("new chat keeps the old one in the history", async ({ page }) => {
  await page.route("**/api/ask/stream", (route) => route.fulfill(answer("24 months.")));
  await page.goto("/");
  await page.getByLabel("Question").fill("What is the warranty?");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByTestId("msg-assistant")).toHaveText("24 months.");

  await page.getByRole("button", { name: "+ New chat" }).click();
  await expect(page.getByRole("heading", { name: "How can I help?" })).toBeVisible();

  await page.locator(".chat-list").getByRole("button", { name: "What is the warranty?" }).click();
  await expect(page.getByTestId("msg-assistant")).toHaveText("24 months.");
});

test("chat history survives a reload", async ({ page }) => {
  await page.route("**/api/ask/stream", (route) => route.fulfill(answer("Open an IT ticket.")));
  await page.goto("/");
  await page.getByRole("button", { name: "How do I request VPN access?" }).click();
  await expect(page.getByTestId("msg-assistant")).toHaveText("Open an IT ticket.");

  await page.reload();
  await expect(page.getByTestId("msg-assistant")).toHaveText("Open an IT ticket.");
});
