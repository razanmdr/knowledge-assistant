import { expect, test } from "@playwright/test";
import { CONFIG, doc, json, signedIn } from "./fixtures.js";

test("the interface switches to Indonesian and remembers it", async ({ page }) => {
  await signedIn(page, "lena");
  await page.route("**/api/documents", (route) => route.fulfill(json([doc("faq.md", 2)])));
  await page.goto("/");

  await page.getByLabel("Language").selectOption("id");

  await expect(page.getByRole("heading", { name: "Ada yang bisa dibantu?" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Kirim" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Buat laporan" })).toBeVisible();
  await expect(page.getByTestId("stats")).toHaveText("1 dokumen · 2 potongan");
  await expect(page.locator(".example")).toHaveText(CONFIG.examples.id);
  await expect(page.locator("html")).toHaveAttribute("lang", "id");

  await page.reload();
  await expect(page.getByRole("button", { name: "Kirim" })).toBeVisible();
});

test("German interface", async ({ page }) => {
  await signedIn(page, "lena", "de");
  await page.route("**/api/documents", (route) => route.fulfill(json([])));
  await page.goto("/");

  await expect(page.getByRole("heading", { name: "Wie kann ich helfen?" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Neu indexieren" })).toBeVisible();
});

test("the login page follows the chosen language", async ({ page }) => {
  await page.route("**/api/config", (route) => route.fulfill(json(CONFIG)));
  await page.goto("/");
  await page.getByLabel("Language").selectOption("id");

  await expect(page.getByRole("heading", { name: "Masuk" })).toBeVisible();
  await expect(page.getByText("Akun demo: lena, anna – kata sandi demo")).toBeVisible();
});
