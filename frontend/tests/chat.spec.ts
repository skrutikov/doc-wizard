import { test, expect } from "@playwright/test";

test("chat renders, exchanges messages and starts a fresh session", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  const requests: { message: string; session_id: string | null }[] = [];
  const sessionId = "8e912ca4-510b-4fc7-a6d5-0d7a043b685a";
  await page.route("**/api/response/stream", async route => {
    requests.push(route.request().postDataJSON());
    await route.fulfill({ contentType: "text/event-stream", body: [
      {type:"session", session_id:sessionId},
      {type:"delta", text:"Test answer from the document service."},
      {type:"done"},
    ].map(event => "data: " + JSON.stringify(event) + "\n\n").join("") });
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

test("renders partial text before completion and formats Markdown", async ({ page }) => {
  await page.addInitScript(() => {
    const originalFetch = window.fetch.bind(window);
    window.fetch = async (input, init) => {
      if (!String(input).endsWith("/api/response/stream")) return originalFetch(input, init);
      const encoder = new TextEncoder();
      const frame = (event: unknown) => encoder.encode("data: " + JSON.stringify(event) + "\n\n");
      const body = new ReadableStream<Uint8Array>({
        start(controller) {
          controller.enqueue(frame({type:"session", session_id:"8e912ca4-510b-4fc7-a6d5-0d7a043b685a"}));
          const partial = frame({type:"delta", text:"**Streaming** Grüße"});
          const cut = partial.indexOf(195) + 1; // split within the UTF-8 encoding of ü
          controller.enqueue(partial.slice(0,cut));
          controller.enqueue(partial.slice(cut));
          (window as any).finishStream = () => {
            controller.enqueue(frame({type:"delta", text:"\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n~~~python\nprint(1)\n~~~\n\n<img src=x onerror=alert(1)>"}));
            controller.enqueue(frame({type:"done"}));
            controller.close();
          };
        }
      });
      return new Response(body, {headers:{"Content-Type":"text/event-stream"}});
    };
  });
  await page.goto("/");
  await page.getByRole("textbox", {name:"Your question"}).fill("Compare concepts");
  await page.getByRole("button", {name:"Send"}).click();
  await expect(page.locator(".answer strong")).toHaveText("Streaming");
  await expect(page.locator(".answer")).toContainText("Grüße");
  await expect(page.getByRole("button", {name:"Stop"})).toBeVisible();
  await expect(page.getByRole("table")).toHaveCount(0);
  await page.evaluate(() => (window as any).finishStream());
  await expect(page.getByRole("table")).toBeVisible();
  await expect(page.locator(".answer pre code")).toContainText("print(1)");
  await expect(page.locator(".answer img")).toHaveCount(0);
  await expect(page.getByRole("button", {name:"Send"})).toBeVisible();
});

test("incomplete response is reported rather than silently accepted", async ({ page }) => {
  await page.route("**/api/response/stream", route => route.fulfill({
    contentType:"text/event-stream",
    body:'data: {"type":"session","session_id":"8e912ca4-510b-4fc7-a6d5-0d7a043b685a"}\n\n' +
      'data: {"type":"delta","text":"Partial answer"}\n\n',
  }));
  await page.goto("/");
  await page.getByRole("textbox", {name:"Your question"}).fill("Question");
  await page.getByRole("button", {name:"Send"}).click();
  await expect(page.getByRole("alert")).toContainText("The response ended unexpectedly");
  await expect(page.getByRole("button", {name:"Send"})).toBeVisible();
});

test("Stop cancels the HTTP request and restores the composer", async ({ page }) => {
  await page.addInitScript(() => {
    const originalFetch = window.fetch.bind(window);
    window.fetch = async (input, init) => {
      if (!String(input).endsWith("/api/response/stream")) return originalFetch(input, init);
      const encoder = new TextEncoder();
      const frame = (event: unknown) => encoder.encode("data: " + JSON.stringify(event) + "\n\n");
      const body = new ReadableStream<Uint8Array>({
        start(controller) {
          controller.enqueue(frame({type:"session", session_id:"8e912ca4-510b-4fc7-a6d5-0d7a043b685a"}));
          controller.enqueue(frame({type:"delta", text:"Partial answer"}));
          init?.signal?.addEventListener("abort", () => {
            (window as any).streamAborted = true;
            controller.error(new DOMException("Aborted", "AbortError"));
          }, {once:true});
        }
      });
      return new Response(body, {headers:{"Content-Type":"text/event-stream"}});
    };
  });
  await page.goto("/");
  await page.getByRole("textbox", {name:"Your question"}).fill("Question");
  await page.getByRole("button", {name:"Send"}).click();
  await expect(page.locator(".answer")).toContainText("Partial answer");
  await page.getByRole("button", {name:"Stop"}).click();
  await expect.poll(() => page.evaluate(() => (window as any).streamAborted)).toBe(true);
  await expect(page.getByRole("button", {name:"Send"})).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("completed answer displays server-supplied source links and retrieval scores", async ({ page }) => {
  const sources = [{
    citation:"S1", chunk_id:"nist-145-p5-c1", document_id:"nist-sp-800-145",
    title:"The NIST Definition of Cloud Computing", year:2011, page:5,
    url:"https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-145.pdf", score:0.8765
  }];
  await page.route("**/api/response/stream", route => route.fulfill({
    contentType:"text/event-stream",
    body:[
      {type:"session", session_id:"8e912ca4-510b-4fc7-a6d5-0d7a043b685a"},
      {type:"delta", text:"Cloud computing has five essential characteristics [S1]."},
      {type:"done", sources},
    ].map(event => "data: " + JSON.stringify(event) + "\n\n").join("")
  }));
  await page.goto("/");
  await page.getByRole("textbox", {name:"Your question"}).fill("What is cloud computing?");
  await page.getByRole("button", {name:"Send"}).click();
  await expect(page.locator(".answer")).toContainText("Cloud computing has five essential characteristics [S1].");
  await expect(page.getByText("Retrieved sources", {exact:true})).toBeVisible();
  const link = page.getByRole("link", {name:"The NIST Definition of Cloud Computing (2011)"});
  await expect(link).toHaveAttribute("href", sources[0].url + "#page=5");
  await expect(page.locator(".answer")).toContainText("PDF page 5");
  await expect(page.locator(".answer")).toContainText("cosine 0.876");
  await expect(page.getByRole("button", {name:"Send"})).toBeVisible();
});
