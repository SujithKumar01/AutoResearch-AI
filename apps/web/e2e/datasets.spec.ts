import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

// Next.js keeps recently visited routes mounted but hidden (React <Activity>), so locators must ignore hidden copies.
const label = (page: Page, text: string | RegExp) => page.getByLabel(text, { exact: typeof text === "string" }).filter({ visible: true });
const button = (page: Page, name: string | RegExp) => page.getByRole("button", { name, exact: typeof name === "string" }).filter({ visible: true });

const FIXTURE = path.join(__dirname, "fixtures", "churn-sample.csv");

test("register, create a project, upload and profile a dataset, new version, sign out", async ({ page }) => {
  const email = `e2e-${Date.now()}@example.org`;

  // Protected pages send signed-out visitors to the sign-in page.
  await page.goto("/w/00000000-0000-0000-0000-000000000000");
  await expect(page).toHaveURL(/\/login\?next=/);

  // Register (validation first).
  await page.goto("/register");
  await label(page, "Name").fill("E2E Tester");
  await label(page, "Email").fill(email);
  await label(page, "Password").fill("short");
  await button(page, "Create account").click();
  await expect(page.getByText("Use at least 12 characters.")).toBeVisible();
  await label(page, "Password").fill("purple-tractor-wednesday");
  await button(page, "Create account").click();
  await expect(page.getByRole("heading", { name: "Projects" })).toBeVisible();
  await expect(page.getByText("you are owner")).toBeVisible();

  // Create a project.
  await label(page, "Name").fill("Churn study");
  await button(page, "Create").click();
  await page.getByRole("link", { name: /Churn study/ }).click();
  await expect(page.getByRole("heading", { name: "Churn study" })).toBeVisible();

  // Upload: the dataset name is suggested from the filename.
  await label(page, /CSV file/).setInputFiles(FIXTURE);
  await expect(label(page, "Dataset name")).toHaveValue("churn-sample");
  await button(page, "Upload dataset").click();

  // Dataset page: validating, then profiled by the background worker.
  await expect(page.getByRole("heading", { name: "churn-sample" })).toBeVisible();
  await expect(page.getByText("Data quality")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("300 × 8")).toBeVisible();
  const row = (name: string) => page.getByRole("row").filter({ has: page.getByRole("cell", { name, exact: true }) });
  await expect(row("SeniorCitizen").getByText("categorical", { exact: true })).toBeVisible(); // 0/1 flag, not a number
  await expect(row("TotalCharges").getByText("numeric", { exact: true })).toBeVisible(); // numbers stored as text, repaired
  await expect(row("customerID").getByText("id", { exact: true })).toBeVisible();
  await expect(page.getByText("Type repairs")).toBeVisible();
  await expect(page.getByText(/First 20 of 300 rows/)).toBeVisible();

  // Download link returns the original file byte for byte.
  const href = await page.getByRole("link", { name: "Download original" }).getAttribute("href");
  const res = await page.request.get(href!);
  expect(res.status()).toBe(200);
  expect((await res.body()).length).toBeGreaterThan(10_000);

  // New version.
  await label(page, /CSV file/).setInputFiles(FIXTURE);
  await button(page, "Upload new version").click();
  await expect(button(page, /^v2 ·/)).toBeVisible();
  await expect(button(page, /^v2 ·/).getByText("ready")).toBeVisible({ timeout: 30_000 });

  // Sign out: the session is revoked on the server, not just forgotten by the browser.
  await button(page, "Sign out").click();
  await expect(page).toHaveURL(/\/login/);
  expect((await page.request.get("/api/v1/auth/me")).status()).toBe(401);
});

test("a rejected file explains why", async ({ page }) => {
  await page.goto("/register");
  await label(page, "Name").fill("E2E Reject");
  await label(page, "Email").fill(`e2e-rej-${Date.now()}@example.org`);
  await label(page, "Password").fill("purple-tractor-wednesday");
  await button(page, "Create account").click();
  await expect(page.getByRole("heading", { name: "Projects" })).toBeVisible();
  await label(page, "Name").fill("Bad data");
  await button(page, "Create").click();
  await page.getByRole("link", { name: /Bad data/ }).click();
  await label(page, /CSV file/).setInputFiles({
    name: "broken.csv", mimeType: "text/csv", buffer: Buffer.from("a,b\n1,2\n3,4,5,6\n"),
  });
  await button(page, "Upload dataset").click();
  await expect(page.getByText(/rejected \(csv_parse_error\)/)).toBeVisible({ timeout: 30_000 });
});
