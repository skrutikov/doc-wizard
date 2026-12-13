import React, { useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { AssistantRuntimeProvider, useLocalRuntime, ThreadPrimitive, ComposerPrimitive, MessagePrimitive, type ChatModelAdapter } from "@assistant-ui/react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { readChatEvents } from "./stream";
import { formatSources } from "./citations";
import "./style.css";

function Workspace() {
  const session = useRef<string | null>(null);
  const [generation, setGeneration] = useState(0);
  return <Chat key={generation} session={session} onNew={() => {
    const id = session.current;
    session.current = null;
    setGeneration(n => n + 1);
    if (id) void fetch("/api/reset-session", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({session_id:id})}).catch(() => {});
  }}/>;
}

function Chat({session,onNew}: {session: React.MutableRefObject<string | null>; onNew: () => void}) {
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  const adapter = useMemo<ChatModelAdapter>(() => ({
    async *run({messages,abortSignal}) {
      setError("");
      setBusy(true);
      try {
        const last = messages[messages.length - 1];
        const message = last.content.map(part => part.type === "text" ? part.text : "").join("\n");
        const response = await fetch("/api/response/stream", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({message,session_id:session.current}),signal:abortSignal});
        let answer = "";
        for await (const event of readChatEvents(response)) {
          if (abortSignal.aborted) return;
          if (event.type === "session") session.current = event.session_id;
          else if (event.type === "delta") {
            answer += event.text;
            // assistant-ui expects cumulative message snapshots, not individual deltas.
            yield {content:[{type:"text",text:answer}]};
          } else if (event.type === "error") throw new Error(event.message);
          else if (event.type === "done") {
            const sources = formatSources(event.sources ?? []);
            if (sources) yield {content:[{type:"text",text:answer},{type:"text",text:sources}]};
            return;
          }
        }
      } catch (e) {
        if (!abortSignal.aborted) setError(e instanceof Error ? e.message : "Request failed.");
        throw e;
      } finally {setBusy(false);}
    }
  }), [session]);
  const runtime = useLocalRuntime(adapter);
  return <AssistantRuntimeProvider runtime={runtime}>
    <div className="layout">
      <aside><h1>DocWizard<span> / beta</span></h1><p className="muted">Document intelligence</p>
        <button className="new" onClick={onNew} disabled={busy}>＋ New chat</button>
        <h2>Knowledge base</h2><div className="document">▤ Indexed documents<br/><small>Default: NIST publications</small></div>
        <p className="note">Document uploads are not yet supported. Source links refer to the original PDF pages.</p>
      </aside>
      <main><header>Document assistant <span className="status">Local demo</span></header>
        <ThreadPrimitive.Root className="thread">
          <ThreadPrimitive.Viewport className="viewport">
            <ThreadPrimitive.Empty><div className="welcome"><div className="mark">✦</div><h2>Ask your documents</h2><p>Explore NIST publications about cloud computing, contingency planning, container security and generative AI risks.</p><p className="example">What are the five essential characteristics of cloud computing?</p></div></ThreadPrimitive.Empty>
            <ThreadPrimitive.Messages components={{UserMessage,AssistantMessage}}/>
            {busy && <div className="working" role="status">Searching knowledge and generating answer…</div>}
          </ThreadPrimitive.Viewport>
          <div className="bottom">{error && <p role="alert" className="error">{error}</p>}
            <ComposerPrimitive.Root className="composer">
              <ComposerPrimitive.Input className="input" placeholder="Ask a question…" aria-label="Your question" maxLength={4000}/>
              {busy ? <ComposerPrimitive.Cancel className="send stop">Stop</ComposerPrimitive.Cancel> : <ComposerPrimitive.Send className="send">Send ↑</ComposerPrimitive.Send>}
            </ComposerPrimitive.Root><p className="foot">AI can make mistakes. Verify important information.</p>
          </div>
        </ThreadPrimitive.Root>
      </main>
    </div>
  </AssistantRuntimeProvider>;
}
function UserMessage(){return <MessagePrimitive.Root className="message user"><div className="bubble"><MessagePrimitive.Parts/></div></MessagePrimitive.Root>;}
function MarkdownText({text}: {text: string}) {
  return <Markdown remarkPlugins={[remarkGfm]} skipHtml disallowedElements={["img"]} components={{
    a: ({node, ...props}) => <a {...props} target="_blank" rel="noopener noreferrer"/>,
    table: ({node, ...props}) => <div className="table-scroll"><table {...props}/></div>,
  }}>{text}</Markdown>;
}
function AssistantMessage(){return <MessagePrimitive.Root className="message assistant"><strong>✦ DocWizard</strong><div className="answer"><MessagePrimitive.Parts components={{Text:MarkdownText}}/></div></MessagePrimitive.Root>;}
createRoot(document.getElementById("root")!).render(<Workspace/>);
