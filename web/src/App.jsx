import { useEffect, useMemo, useState } from "react";
import { api, setToken, setUnauthorizedHandler } from "./api.js";
import ChatView from "./ChatView.jsx";
import { initialLanguage, translator } from "./i18n.js";
import Login, { LanguagePicker } from "./Login.jsx";
import ReportView from "./ReportView.jsx";
import { load, remove, save } from "./storage.js";

const SESSION_KEY = "knowledge-assistant.session";
const LANG_KEY = "knowledge-assistant.lang";
const chatsKey = (userId) => `knowledge-assistant.chats.${userId}`;

const newChat = () => ({ id: `${Date.now()}-${Math.random()}`, title: "", messages: [] });

function loadChats(userId) {
  const saved = load(chatsKey(userId), null);
  return Array.isArray(saved) && saved.length ? saved : [newChat()];
}

export default function App() {
  const [lang, setLangState] = useState(() => initialLanguage(load(LANG_KEY, "")));
  const t = useMemo(() => translator(lang), [lang]);
  const [config, setConfig] = useState(null);
  const [session, setSession] = useState(() => load(SESSION_KEY, null));
  const [notice, setNotice] = useState("");

  setToken(session?.token);

  function setLang(code) {
    setLangState(code);
    save(LANG_KEY, code);
  }

  function signOut(message = "") {
    remove(SESSION_KEY);
    setToken("");
    setSession(null);
    setNotice(message);
  }

  useEffect(() => {
    api("/config").then(setConfig).catch(() => setConfig(null));
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => signOut(t("sessionExpired")));
  }, [t]);

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  if (!session) {
    return (
      <Login
        config={config}
        lang={lang}
        setLang={setLang}
        t={t}
        notice={notice}
        onLogin={(result) => {
          save(SESSION_KEY, result);
          setToken(result.token);
          setNotice("");
          setSession(result);
        }}
      />
    );
  }

  return (
    <Workspace
      key={session.user.id}
      user={session.user}
      config={config}
      lang={lang}
      setLang={setLang}
      t={t}
      onSignOut={() => signOut()}
    />
  );
}

function Workspace({ user, config, lang, setLang, t, onSignOut }) {
  const [view, setView] = useState("chat");
  const [chats, setChats] = useState(() => loadChats(user.id));
  const [activeId, setActiveId] = useState(() => chats[0].id);
  const [documents, setDocuments] = useState(null);
  const [indexing, setIndexing] = useState(false);
  const [notice, setNotice] = useState("");
  const [report, setReport] = useState(null);

  const isAdmin = user.roles.includes("admin");
  const active = chats.find((c) => c.id === activeId) ?? chats[0];

  const loadDocuments = () => api("/documents").then(setDocuments).catch(() => setDocuments(null));

  useEffect(() => {
    loadDocuments();
  }, []);

  useEffect(() => save(chatsKey(user.id), chats), [chats, user.id]);

  const updateChat = (chatId, change) => setChats((all) => all.map((c) => (c.id === chatId ? change(c) : c)));

  const addMessage = (chatId, message) =>
    updateChat(chatId, (c) => ({
      ...c,
      title: c.messages.length === 0 ? message.text.slice(0, 48) : c.title,
      messages: [...c.messages, message],
    }));

  // used while an answer streams in: replace the last (assistant) message, or drop it with null
  const replaceLast = (chatId, message) =>
    updateChat(chatId, (c) => ({ ...c, messages: [...c.messages.slice(0, -1), ...(message ? [message] : [])] }));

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
          <span className="brand-name" title={config?.name}>
            {config?.name ?? "Knowledge Assistant"}
          </span>
        </div>

        <div className="account">
          <div>
            <strong data-testid="user-name">{user.name}</strong>
            <span className="small muted">{user.department}</span>
          </div>
          <button className="link" onClick={onSignOut}>
            {t("signOut")}
          </button>
        </div>

        <div className="nav">
          <button className={view === "chat" ? "active" : ""} onClick={() => setView("chat")}>
            {t("chat")}
          </button>
          <button className={view === "report" ? "active" : ""} onClick={() => setView("report")}>
            {t("createReport")}
          </button>
        </div>

        <nav className="section chats">
          <div className="section-head">
            <h2>{t("chats")}</h2>
            <button className="link" onClick={startNewChat}>
              {t("newChatButton")}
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
                  title={c.title || t("newChat")}
                >
                  {c.title || t("newChat")}
                </button>
              </li>
            ))}
          </ul>
        </nav>

        <section className="section documents">
          <div className="section-head">
            <h2>{t("documents")}</h2>
            {isAdmin && (
              <button className="link" onClick={reindex} disabled={indexing}>
                {indexing ? t("indexing") : t("reindex")}
              </button>
            )}
          </div>
          {documents === null ? (
            <p className="muted small">{t("apiOffline")}</p>
          ) : documents.length === 0 ? (
            <p className="muted small">{isAdmin ? t("nothingIndexed") : t("noDocsForRole")}</p>
          ) : (
            <ul className="doc-list">
              {documents.map((d) => (
                <li key={d.source} title={d.source}>
                  <span className="doc-icon">{d.source.split(".").pop().toUpperCase()}</span>
                  <span className="doc-name">{d.source}</span>
                  {d.has_images && (
                    <span className="badge" title={t("hasImages")}>
                      IMG
                    </span>
                  )}
                  {d.access !== "public" && (
                    <span className="badge restricted" title={t("onlyForRole", { role: d.access })}>
                      {d.access.toUpperCase()}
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
            {documents ? t("stats", { docs: documents.length, chunks: totalChunks }) : ""}
          </p>
        </section>

        <LanguagePicker lang={lang} setLang={setLang} t={t} />
      </aside>

      <div className="main">
        {view === "chat" ? (
          <ChatView
            key={active.id}
            chat={active}
            examples={config?.examples?.[lang] ?? config?.examples?.en ?? []}
            t={t}
            onMessage={addMessage}
            onReplaceLast={replaceLast}
          />
        ) : (
          <ReportView report={report} onReport={setReport} lang={lang} t={t} />
        )}
      </div>
    </div>
  );
}
