// DocWizard's small POST/SSE protocol. Fetch supports request bodies and AbortSignal.
export type ChatEvent =
  | { type: "session"; session_id: string }
  | { type: "delta"; text: string }
  | { type: "done" }
  | { type: "error"; message: string };

function parseFrame(frame: string): ChatEvent | undefined {
  const data = frame.split(/\r?\n/).filter(line => line.startsWith("data:"))
    .map(line => line.slice(5).replace(/^ /, "")).join("\n");
  if (!data) return;
  const event = JSON.parse(data);
  if (event?.type === "session" && typeof event.session_id === "string" && event.session_id)
    return event;
  if (event?.type === "delta" && typeof event.text === "string") return event;
  if (event?.type === "error" && typeof event.message === "string") return event;
  if (event?.type === "done") return event;
  throw new Error("Invalid response event from the document service.");
}

export async function* readChatEvents(response: Response): AsyncGenerator<ChatEvent> {
  if (!response.ok || !response.body ||
      !response.headers.get("content-type")?.includes("text/event-stream"))
    throw new Error("The document service is unavailable. Please try again or start a new chat.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let pending = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      pending += decoder.decode(value, { stream: !done });
      // TCP chunks need not coincide with event boundaries or UTF-8 characters.
      let boundary: RegExpExecArray | null;
      while ((boundary = /\r?\n\r?\n/.exec(pending))) {
        const frame = pending.slice(0, boundary.index);
        pending = pending.slice(boundary.index + boundary[0].length);
        const event = parseFrame(frame);
        if (!event) continue;
        yield event;
        if (event.type === "done" || event.type === "error") return;
      }
      if (done) throw new Error("The response ended unexpectedly. Please try again.");
    }
  } finally {
    try { await reader.cancel(); } catch { /* An aborted fetch is already closed. */ }
    reader.releaseLock();
  }
}
