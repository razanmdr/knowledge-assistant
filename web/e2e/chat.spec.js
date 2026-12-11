import { expect, test } from "@playwright/test";
import { USERS, doc, json } from "./fixtures.js";

const DOCS = [doc("handbook.pdf", 7, "public", true), doc("it-faq.md", 2), doc("nl-200-datasheet.md", 3)];

test.beforeEach(async ({ page }) => {
  await page.route("**/api/users", (route) => route.fulfill(json(USERS)));
  await page.route("**/api/documents", (route) => route.fulfill(json(DOCS)));
});

test("lists indexed documents in the sidebar", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("stats")).toHaveText("3 documents · 12 chunks");
  await expect(page.locator(".doc-list li")).toHaveText(["PDFhandbook.pdfIMG", "MDit-faq.md", "MDnl-200-datasheet.md"]);
});

test("asks a question and shows the answer with sources", async ({ page }) => {
  await page.route("**/api/ask", async (route) => {
    expect(route.request().postDataJSON()).toEqual({ question: "What is the warranty?" });
    await route.fulfill(
      json({
        answer: "The warranty is 24 months [1].",
        sources: [
          { source: "nl-200-datasheet.md", page: null, score: 0.82, excerpt: "Warranty: 24 months", kind: "text", access: "public" },
          { source: "handbook.pdf", page: 4, score: 0.61, excerpt: "General terms", kind: "ocr", access: "hr" },
        ],
      }),
    );
  });

  await page.goto("/");
  await page.getByLabel("Question").fill("What is the warranty?");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByTestId("msg-user")).toHaveText("What is the warranty?");
  const answer = page.getByTestId("msg-assistant");
  await expect(answer).toContainText("The warranty is 24 months [1].");

  await answer.getByText("2 sources").click();
  await expect(answer).toContainText("nl-200-datasheet.md");
  await expect(answer).toContainText("handbook.pdf, p. 4 OCRHR");
  await expect(answer).toContainText("82% match");
});

test("renders markdown in answers", async ({ page }) => {
  await page.route("**/api/ask", (route) =>
    route.fulfill(json({ answer: "Steps:\n\n1. **Anlieferung:** check\n2. **Prüfung:** measure", sources: [] })),
  );

  await page.goto("/");
  await page.getByLabel("Question").fill("Ablauf?");
  await page.getByRole("button", { name: "Send" }).click();

  const answer = page.getByTestId("msg-assistant");
  await expect(answer.locator("ol > li")).toHaveCount(2);
  await expect(answer.locator("strong").first()).toHaveText("Anlieferung:");
  await expect(answer).not.toContainText("**");
});

test("example question chip sends the question", async ({ page }) => {
  await page.route("**/api/ask", (route) => route.fulfill(json({ answer: "Open an IT ticket.", sources: [] })));

  await page.goto("/");
  await page.getByRole("button", { name: "Wie viele Reklamationen hatte Optikwerk?" }).click();

  await expect(page.getByTestId("msg-assistant")).toHaveText("Open an IT ticket.");
});

test("shows the API error when the model is down", async ({ page }) => {
  await page.route("**/api/ask", (route) =>
    route.fulfill(json({ detail: "Language model is not reachable. Is Ollama running?" }, 502)),
  );

  await page.goto("/");
  await page.getByLabel("Question").fill("Anything");
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByRole("alert")).toHaveText("Language model is not reachable. Is Ollama running?");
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
  await page.route("**/api/ask", (route) => route.fulfill(json({ answer: "24 months.", sources: [] })));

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
  await page.route("**/api/ask", (route) => route.fulfill(json({ answer: "Open an IT ticket.", sources: [] })));

  await page.goto("/");
  await page.getByRole("button", { name: "Wie viele Reklamationen hatte Optikwerk?" }).click();
  await expect(page.getByTestId("msg-assistant")).toHaveText("Open an IT ticket.");

  await page.reload();
  await expect(page.getByTestId("msg-assistant")).toHaveText("Open an IT ticket.");
});
