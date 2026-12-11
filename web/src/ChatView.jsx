import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import { stream } from "./api.js";

export default function ChatView({ chat, examples, t, onMessage, onReplaceLast }) {
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const endRef = useRef(null);
  const last = chat.messages[chat.messages.length - 1];

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chat.messages.length, last?.text, loading]);

  async function ask(text) {
    const q = text.trim();
    if (!q || loading) return;
    const chatId = chat.id;
    setQuestion("");
    setError("");
    onMessage(chatId, { role: "user", text: q });
    onMessage(chatId, { role: "assistant", text: "", streaming: true });
    setLoading(true);
    let answer = "";
    let finished = false;
    try {
      await stream("/ask/stream", { body: JSON.stringify({ question: q }) }, (event) => {
        if (event.type === "token") {
          answer += event.text;
          onReplaceLast(chatId, { role: "assistant", text: answer, streaming: true });
        } else if (event.type === "done") {
          finished = true;
          onReplaceLast(chatId, { role: "assistant", text: event.answer, sources: event.sources });
        } else if (event.type === "error") {
          finished = true;
          onReplaceLast(chatId, null);
          setError(event.detail);
        }
      });
      if (!finished) throw new Error(t("apiOffline"));
    } catch (e) {
      onReplaceLast(chatId, null);
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  const waiting = loading && last?.streaming && !last.text;

  return (
    <>
      <header className="topbar">
        <h1>{chat.title || t("newChat")}</h1>
        <span className="muted small">{t("chatSubtitle")}</span>
      </header>

      <main className="chat">
        <div className="thread">
          {chat.messages.length === 0 && (
            <div className="empty">
              <h2>{t("howCanIHelp")}</h2>
              <p className="muted">{t("askAbout")}</p>
              <div className="examples">
                {examples.map((example) => (
                  <button key={example} className="example" onClick={() => ask(example)}>
                    {example}
                  </button>
                ))}
              </div>
            </div>
          )}
          {chat.messages.map((message, i) =>
            message.streaming && !message.text ? null : <Message key={i} {...message} t={t} />,
          )}
          {waiting && <div className="msg assistant muted">{t("searching")}</div>}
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
            placeholder={t("askPlaceholder")}
            aria-label={t("question")}
          />
          <button type="submit" disabled={loading || !question.trim()}>
            {t("send")}
          </button>
        </form>
      </div>
    </>
  );
}

function Message({ role, text, sources, streaming, t }) {
  return (
    <div className={`msg ${role}${streaming ? " streaming" : ""}`} data-testid={`msg-${role}`}>
      <div className="text">{role === "assistant" ? <Markdown>{text}</Markdown> : text}</div>
      {sources?.length > 0 && (
        <details className="sources">
          <summary>{t("sources", { n: sources.length })}</summary>
          <ol>
            {sources.map((s, i) => (
              <li key={i}>
                <strong>
                  {s.source}
                  {s.page ? `, ${t("page")} ${s.page}` : ""}
                </strong>{" "}
                {s.kind === "ocr" && <span className="badge">OCR</span>}
                {s.kind === "vision" && <span className="badge">{t("image")}</span>}
                {s.access && s.access !== "public" && <span className="badge restricted">{s.access.toUpperCase()}</span>}{" "}
                <span className="muted">
                  ({Math.round(s.score * 100)}% {t("match")})
                </span>
                <p>{s.excerpt}</p>
              </li>
            ))}
          </ol>
        </details>
      )}
    </div>
  );
}
