import { useEffect, useState } from "react";
import { api, setUser } from "./api.js";
import ChatView from "./ChatView.jsx";
import ReportView from "./ReportView.jsx";
import { load, save } from "./storage.js";

const USER_KEY = "knowledge-assistant.user";
const chatsKey = (userId) => `knowledge-assistant.chats.${userId}`;
const GROUP_LABELS = { hr: "HR", qa: "QA" };

const newChat = () => ({ id: `${Date.now()}-${Math.random()}`, title: "New chat", messages: [] });

function loadChats(userId) {
  const saved = load(chatsKey(userId), null);
  return Array.isArray(saved) && saved.length ? saved : [newChat()];
}

export default function App() {
  const [users, setUsers] = useState([]);
  const [userId, setUserId] = useState(() => load(USER_KEY, ""));
  const [view, setView] = useState("chat");
  const [chats, setChats] = useState(() => loadChats(userId));
  const [activeId, setActiveId] = useState(() => chats[0].id);
  const [documents, setDocuments] = useState(null);
  const [indexing, setIndexing] = useState(false);
  const [notice, setNotice] = useState("");
  const [report, setReport] = useState(null);

  const user = users.find((u) => u.id === userId);
  const isAdmin = user?.roles.includes("admin");
  const active = chats.find((c) => c.id === activeId) ?? chats[0];

  setUser(userId);

  // Load the demo users once; pick the saved one, else the first admin.
  useEffect(() => {
    api("/users")
      .then((list) => {
        setUsers(list);
        if (!list.some((u) => u.id === userId)) {
          switchUser((list.find((u) => u.roles.includes("admin")) ?? list[0])?.id ?? "");
        }
      })
      .catch(() => setUsers([]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const loadDocuments = () => api("/documents").then(setDocuments).catch(() => setDocuments(null));

  useEffect(() => {
    loadDocuments();
  }, [userId]);

  useEffect(() => save(chatsKey(userId), chats), [chats, userId]);

  function switchUser(id) {
    setUser(id);
    setUserId(id);
    save(USER_KEY, id);
    const userChats = loadChats(id);
    setChats(userChats);
    setActiveId(userChats[0].id);
    setNotice("");
  }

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

  function startNewChat() {
    setView("chat");
    if (active.messages.length === 0) return;
    const chat = newChat();
    setChats((all) => [chat, ...all]);
    setActiveId(chat.id);
  }

  async function reindex() {
    setIndexing(true);
    setNotice("");
    try {
      await api("/ingest", { method: "POST" });
      await loadDocuments();
    } catch (e) {
      setNotice(e.message);
    } finally {
      setIndexing(false);
    }
  }

  const totalChunks = documents?.reduce((sum, d) => sum + d.chunks, 0) ?? 0;

  return (
    <div className="layout">
      <aside className="sidebar no-print">
        <div className="brand">
          <span className="logo">KA</span>
          <span>Knowledge Assistant</span>
        </div>

        {users.length > 0 && (
          <label className="user-switch">
            <span className="small muted">Signed in as (demo)</span>
            <select value={userId} onChange={(e) => switchUser(e.target.value)} aria-label="User">
              {users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name} · {u.department}
                </option>
              ))}
            </select>
          </label>
        )}

        <div className="nav">
          <button className={view === "chat" ? "active" : ""} onClick={() => setView("chat")}>
            Chat
          </button>
          <button className={view === "report" ? "active" : ""} onClick={() => setView("report")}>
            Create report
          </button>
        </div>

        <nav className="section chats">
          <div className="section-head">
            <h2>Chats</h2>
            <button className="link" onClick={startNewChat}>
              + New chat
            </button>
          </div>
          <ul className="chat-list">
            {chats.map((c) => (
              <li key={c.id}>
                <button
                  className={view === "chat" && c.id === active.id ? "active" : ""}
                  onClick={() => {
                    setActiveId(c.id);
                    setView("chat");
                  }}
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
            {isAdmin && (
              <button className="link" onClick={reindex} disabled={indexing}>
                {indexing ? "Indexing…" : "Re-index"}
              </button>
            )}
          </div>
          {documents === null ? (
            <p className="muted small">API offline</p>
          ) : documents.length === 0 ? (
            <p className="muted small">{isAdmin ? "Nothing indexed yet. Click Re-index." : "No documents for your role."}</p>
          ) : (
            <ul className="doc-list">
              {documents.map((d) => (
                <li key={d.source} title={d.source}>
                  <span className="doc-icon">{d.source.split(".").pop().toUpperCase()}</span>
                  <span className="doc-name">{d.source}</span>
                  {d.has_images && <span className="badge" title="Contains scanned pages or images">IMG</span>}
                  {d.access !== "public" && (
                    <span className="badge restricted" title={`Only for role ${d.access}`}>
                      {GROUP_LABELS[d.access] ?? d.access}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          )}
          {notice && (
            <p className="error small" role="alert">
              {notice}
            </p>
          )}
          <p className="muted small" data-testid="stats">
            {documents ? `${documents.length} documents · ${totalChunks} chunks` : ""}
          </p>
        </section>
      </aside>

      <div className="main">
        {view === "chat" ? (
          <ChatView key={`${userId}-${active.id}`} chat={active} onMessage={addMessage} />
        ) : (
          <ReportView report={report} onReport={setReport} />
        )}
      </div>
    </div>
  );
}
