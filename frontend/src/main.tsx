import React, { useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { AssistantRuntimeProvider, useLocalRuntime, ThreadPrimitive, ComposerPrimitive, MessagePrimitive, type ChatModelAdapter } from "@assistant-ui/react";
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
    async run({messages,abortSignal}) {
      setError("");
      setBusy(true);
      try {
        const last = messages[messages.length - 1];
        const message = last.content.map(part => part.type === "text" ? part.text : "").join("\n");
        const response = await fetch("/api/response", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({message,session_id:session.current}),signal:abortSignal});
        if (!response.ok) throw new Error("The document service is unavailable. Please try again or start a new chat.");
        const data = await response.json() as {session_id:string;answer:string};
        session.current = data.session_id;
        return {content:[{type:"text",text:data.answer}]};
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
        <h2>Knowledge base</h2><div className="document">▤ Demo knowledge base<br/><small>Predefined · read only</small></div>
        <p className="note">Document uploads and source citations are planned for later versions.</p>
      </aside>
      <main><header>Document assistant <span className="status">Local demo</span></header>
        <ThreadPrimitive.Root className="thread">
          <ThreadPrimitive.Viewport className="viewport">
            <ThreadPrimitive.Empty><div className="welcome"><div className="mark">✦</div><h2>Ask your documents</h2><p>Explore the predefined knowledge base about RAG, cloud architecture and backups.</p><p className="example">What is the difference between high availability and fault tolerance?</p></div></ThreadPrimitive.Empty>
            <ThreadPrimitive.Messages components={{UserMessage,AssistantMessage}}/>
            {busy && <div className="working" role="status">Searching knowledge and generating answer…</div>}
          </ThreadPrimitive.Viewport>
          <div className="bottom">{error && <p role="alert" className="error">{error}</p>}
            <ComposerPrimitive.Root className="composer">
              <ComposerPrimitive.Input className="input" placeholder="Ask a question…" aria-label="Your question" maxLength={4000}/>
              <ComposerPrimitive.Send className="send" disabled={busy}>Send ↑</ComposerPrimitive.Send>
            </ComposerPrimitive.Root><p className="foot">AI can make mistakes. Verify important information.</p>
          </div>
        </ThreadPrimitive.Root>
      </main>
    </div>
  </AssistantRuntimeProvider>;
}
function UserMessage(){return <MessagePrimitive.Root className="message user"><div className="bubble"><MessagePrimitive.Parts/></div></MessagePrimitive.Root>;}
function AssistantMessage(){return <MessagePrimitive.Root className="message assistant"><strong>✦ DocWizard</strong><div className="answer"><MessagePrimitive.Parts/></div></MessagePrimitive.Root>;}
createRoot(document.getElementById("root")!).render(<Workspace/>);
