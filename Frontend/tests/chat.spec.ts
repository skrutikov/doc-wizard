import { test, expect } from "@playwright/test";

test("chat renders, exchanges messages and starts a fresh session", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  const requests: { message: string; session_id: string | null }[] = [];
  const sessionId = "8e912ca4-510b-4fc7-a6d5-0d7a043b685a";
  await page.route("**/api/response", async route => {
    requests.push(route.request().postDataJSON());
    await route.fulfill({ json: { session_id: sessionId, answer: "Test answer from the document service." } });
  });
  await page.route("**/api/reset-session", route => route.fulfill({ json: { ok: true } }));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Ask your documents" })).toBeVisible();
  const input = page.getByRole("textbox", { name: "Your question" });
  await input.fill("What is RAG?");
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByText("Test answer from the document service.")).toBeVisible();
  await expect(page.getByText("What is RAG?", { exact: true })).toBeVisible();
  await input.fill("What about backups?");
  await page.getByRole("button", { name: "Send" }).click();
  await expect.poll(() => requests.length).toBe(2);
  await expect(page.getByText("Test answer from the document service.")).toHaveCount(2);
  expect(requests[0].session_id).toBeNull();
  expect(requests[1].session_id).toBe(sessionId);
  await page.getByRole("button", { name: "New chat" }).click();
  await expect(page.getByRole("heading", { name: "Ask your documents" })).toBeVisible();
  await expect(page.getByText("Test answer from the document service.")).toHaveCount(0);
  expect(errors).toEqual([]);
});
