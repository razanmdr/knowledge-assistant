import { expect, test } from "@playwright/test";
import { USERS, json } from "./fixtures.js";

// 1x1 transparent PNG
const PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=";

const REPORT = {
  title: "Halbjahr 2026",
  markdown: [
    "# Halbjahr 2026",
    "## Management Summary",
    "- Vertrieb über Plan.",
    "## Kennzahlen (automatisch berechnet)",
    "| Kennzahl | Summe |",
    "|---|---:|",
    "| Umsatz Ist (T€) | 1.212 |",
  ].join("\n"),
  charts: [{ title: "Vertrieb", png: PNG }],
  warnings: ["Zahlen im Text, die nicht in den Quelldaten stehen: 27,9"],
  divisions: ["Vertrieb"],
};

test.beforeEach(async ({ page }) => {
  await page.route("**/api/users", (route) => route.fulfill(json(USERS)));
  await page.route("**/api/documents", (route) => route.fulfill(json([])));
});

const file = (name) => ({ name, mimeType: "application/octet-stream", buffer: Buffer.from("x") });

test("uploads files and shows the report with table, chart and number warning", async ({ page }) => {
  let body = "";
  await page.route("**/api/reports", (route) => {
    body = route.request().postData() ?? "";
    return route.fulfill(json(REPORT));
  });

  await page.goto("/");
  await page.getByRole("button", { name: "Create report" }).click();
  await page.getByLabel("Files").setInputFiles([file("vertrieb.xlsx"), file("produktion.pdf"), file("notes.docx")]);

  // unsupported files are ignored
  await expect(page.locator(".file-list li")).toHaveCount(2);

  await page.getByLabel("Report title").fill("Halbjahr 2026");
  await page.getByRole("button", { name: "Generate report" }).click();

  const report = page.getByTestId("report");
  await expect(report.getByRole("heading", { name: "Halbjahr 2026" })).toBeVisible();
  await expect(report.locator("table td").nth(1)).toHaveText("1.212");
  await expect(report.getByRole("img", { name: "Chart: Vertrieb" })).toBeVisible();
  await expect(page.getByRole("note")).toContainText("27,9");

  expect(body).toContain('filename="vertrieb.xlsx"');
  expect(body).toContain('filename="produktion.pdf"');
  expect(body).toContain("Halbjahr 2026");
});

test("files can be removed before generating", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Create report" }).click();
  await page.getByLabel("Files").setInputFiles([file("vertrieb.xlsx"), file("logistik.csv")]);

  await page.getByRole("button", { name: "Remove vertrieb.xlsx" }).click();

  await expect(page.locator(".file-list li")).toHaveText([/logistik\.csv/]);
});

test("shows the server error", async ({ page }) => {
  await page.route("**/api/reports", (route) =>
    route.fulfill(json({ detail: "Language model is not reachable. Is Ollama running?" }, 502)),
  );

  await page.goto("/");
  await page.getByRole("button", { name: "Create report" }).click();
  await page.getByLabel("Files").setInputFiles([file("vertrieb.xlsx")]);
  await page.getByRole("button", { name: "Generate report" }).click();

  await expect(page.getByRole("alert")).toHaveText("Language model is not reachable. Is Ollama running?");
});

test("report stays when switching to chat and back", async ({ page }) => {
  await page.route("**/api/reports", (route) => route.fulfill(json(REPORT)));

  await page.goto("/");
  await page.getByRole("button", { name: "Create report" }).click();
  await page.getByLabel("Files").setInputFiles([file("vertrieb.xlsx")]);
  await page.getByRole("button", { name: "Generate report" }).click();
  await expect(page.getByTestId("report")).toBeVisible();

  await page.getByRole("button", { name: "Chat", exact: true }).click();
  await page.getByRole("button", { name: "Create report" }).click();

  await expect(page.getByTestId("report")).toBeVisible();
});

test("download button saves the markdown", async ({ page }) => {
  await page.route("**/api/reports", (route) => route.fulfill(json(REPORT)));

  await page.goto("/");
  await page.getByRole("button", { name: "Create report" }).click();
  await page.getByLabel("Files").setInputFiles([file("vertrieb.xlsx")]);
  await page.getByRole("button", { name: "Generate report" }).click();

  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download Markdown" }).click();
  expect((await download).suggestedFilename()).toBe("Halbjahr 2026.md");
});
