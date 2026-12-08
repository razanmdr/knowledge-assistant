import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import { api } from "./api.js";

const EXAMPLES = [
  "What is the warranty period of the NL-200 lens module?",
  "Wie läuft die Wareneingangsprüfung ab?",
  "How do I request VPN access?",
];
const STORAGE_KEY = "knowledge-assistant.chats";

const newChat = () => ({ id: `${Date.now()}-${Math.random()}`, title: "New chat", messages: [] });

function loadChats() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY));
    if (Array.isArray(saved) && saved.length) return saved;
  } catch {
    /* storage unavailable or corrupt: start fresh */
  }
  return [newChat()];
}

export default function App() {
  const [chats, setChats] = useState(loadChats);
  const [activeId, setActiveId] = useState(() => chats[0].id);
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [indexing, setIndexing] = useState(false);
  const [documents, setDocuments] = useState(null);
  const [error, setError] = useState("");
  const endRef = useRef(null);

  const active = chats.find((c) => c.id === activeId) ?? chats[0];

  const loadDocuments = () => api("/documents").then(setDocuments).catch(() => setDocuments(null));

  useEffect(() => {
    loadDocuments();
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(chats));
    } catch {
      /* ignore: history just won't persist */
    }
  }, [chats]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [active.messages.length, loading]);

  const addMessage = (chatId, message) =>
    setChats((all) =>
      all.map((c) =>
        c.id !== chatId
          ? c
          : {
              ...c,
              title: c.messages.length === 0 ? message.text.slice(0, 48) : c.title,
              messages: [...c.messages, message],
            },
      ),
    );

  async function ask(text) {
    const q = text.trim();
    if (!q || loading) return;
    const chatId = active.id;
    setQuestion("");
    setError("");
    addMessage(chatId, { role: "user", text: q });
    setLoading(true);
    try {
      const res = await api("/ask", { method: "POST", body: JSON.stringify({ question: q }) });
      addMessage(chatId, { role: "assistant", text: res.answer, sources: res.sources });
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  async function reindex() {
    setIndexing(true);
    setError("");
    try {
      await api("/ingest", { method: "POST" });
      await loadDocuments();
    } catch (e) {
      setError(e.message);
    } finally {
      setIndexing(false);
    }
  }

  function startNewChat() {
    if (active.messages.length === 0) return;
    const chat = newChat();
    setChats((all) => [chat, ...all]);
    setActiveId(chat.id);
    setError("");
  }

  const totalChunks = documents?.reduce((sum, d) => sum + d.chunks, 0) ?? 0;

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">
          <span className="logo">KA</span>
          <span>Knowledge Assistant</span>
        </div>

        <button className="new-chat" onClick={startNewChat}>
          + New chat
        </button>

        <nav className="section">
          <h2>Chats</h2>
          <ul className="chat-list">
            {chats.map((c) => (
              <li key={c.id}>
                <button
                  className={c.id === active.id ? "active" : ""}
                  onClick={() => setActiveId(c.id)}
                  title={c.title}
                >
                  {c.title}
                </button>
              </li>
            ))}
          </ul>
        </nav>

        <section className="section documents">
          <div className="section-head">
            <h2>Documents</h2>
            <button className="link" onClick={reindex} disabled={indexing}>
              {indexing ? "Indexing…" : "Re-index"}
            </button>
          </div>
          {documents === null ? (
            <p className="muted small">API offline</p>
          ) : documents.length === 0 ? (
            <p className="muted small">Nothing indexed yet. Click Re-index.</p>
          ) : (
            <ul className="doc-list">
              {documents.map((d) => (
                <li key={d.source} title={d.source}>
                  <span className="doc-icon">{d.source.split(".").pop().toUpperCase()}</span>
                  <span className="doc-name">{d.source}</span>
                </li>
              ))}
            </ul>
          )}
          <p className="muted small" data-testid="stats">
            {documents ? `${documents.length} documents · ${totalChunks} chunks` : ""}
          </p>
        </section>
      </aside>

      <div className="main">
        <header className="topbar">
          <h1>{active.title}</h1>
          <span className="muted small">Answers only from indexed documents, with sources</span>
        </header>

        <main className="chat">
          <div className="thread">
            {active.messages.length === 0 && (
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
            {active.messages.map((message, i) => (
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
      </div>
    </div>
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
