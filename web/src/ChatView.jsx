import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import { api } from "./api.js";

const EXAMPLES = [
  "What is the warranty period of the NL-200 lens module?",
  "Wie läuft die Wareneingangsprüfung ab?",
  "Wie viele Reklamationen hatte Optikwerk?",
];

const GROUP_LABELS = { hr: "HR", qa: "QA" };

export default function ChatView({ chat, onMessage }) {
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chat.messages.length, loading]);

  useEffect(() => setError(""), [chat.id]);

  async function ask(text) {
    const q = text.trim();
    if (!q || loading) return;
    const chatId = chat.id;
    setQuestion("");
    setError("");
    onMessage(chatId, { role: "user", text: q });
    setLoading(true);
    try {
      const res = await api("/ask", { method: "POST", body: JSON.stringify({ question: q }) });
      onMessage(chatId, { role: "assistant", text: res.answer, sources: res.sources });
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <header className="topbar">
        <h1>{chat.title}</h1>
        <span className="muted small">Answers only from documents you may read, with sources</span>
      </header>

      <main className="chat">
        <div className="thread">
          {chat.messages.length === 0 && (
            <div className="empty">
              <h2>How can I help?</h2>
              <p className="muted">Ask about products, processes or IT, in English or German.</p>
              <div className="examples">
                {EXAMPLES.map((example) => (
                  <button key={example} className="example" onClick={() => ask(example)}>
                    {example}
                  </button>
                ))}
              </div>
            </div>
          )}
          {chat.messages.map((message, i) => (
            <Message key={i} {...message} />
          ))}
          {loading && <div className="msg assistant muted">Searching documents…</div>}
          <div ref={endRef} />
        </div>
      </main>

      <div className="composer-wrap">
        {error && (
          <div className="error" role="alert">
            {error}
          </div>
        )}
        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault();
            ask(question);
          }}
        >
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask a question…"
            aria-label="Question"
          />
          <button type="submit" disabled={loading || !question.trim()}>
            Send
          </button>
        </form>
      </div>
    </>
  );
}

function Message({ role, text, sources }) {
  return (
    <div className={`msg ${role}`} data-testid={`msg-${role}`}>
      <div className="text">{role === "assistant" ? <Markdown>{text}</Markdown> : text}</div>
      {sources?.length > 0 && (
        <details className="sources">
          <summary>{sources.length} sources</summary>
          <ol>
            {sources.map((s, i) => (
              <li key={i}>
                <strong>
                  {s.source}
                  {s.page ? `, p. ${s.page}` : ""}
                </strong>{" "}
                {s.kind === "ocr" && <span className="badge">OCR</span>}
                {s.kind === "vision" && <span className="badge">Image</span>}
                {s.access && s.access !== "public" && (
                  <span className="badge restricted">{GROUP_LABELS[s.access] ?? s.access}</span>
                )}{" "}
                <span className="muted">({Math.round(s.score * 100)}% match)</span>
                <p>{s.excerpt}</p>
              </li>
            ))}
          </ol>
        </details>
      )}
    </div>
  );
}
