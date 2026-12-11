import { useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { stream } from "./api.js";
import { LANGUAGES } from "./i18n.js";

const ACCEPT = ".xlsx,.csv,.pdf";

export default function ReportView({ report, onReport, lang, t }) {
  const [files, setFiles] = useState([]);
  const [title, setTitle] = useState("");
  const [language, setLanguage] = useState(lang);
  const [progress, setProgress] = useState(null);
  const [loading, setLoading] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState("");
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef(null);

  useEffect(() => {
    if (!loading) return;
    setElapsed(0);
    const timer = setInterval(() => setElapsed((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, [loading]);

  function addFiles(list) {
    const incoming = Array.from(list).filter((f) => /\.(xlsx|csv|pdf)$/i.test(f.name));
    setFiles((current) => [...current.filter((f) => !incoming.some((n) => n.name === f.name)), ...incoming]);
  }

  async function generate(e) {
    e.preventDefault();
    if (!files.length || loading) return;
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    form.append("title", title);
    form.append("language", language);
    setError("");
    setProgress(null);
    setLoading(true);
    let finished = false;
    try {
      await stream("/reports/stream", { body: form }, (event) => {
        if (event.type === "progress") setProgress(event);
        else if (event.type === "done") {
          finished = true;
          onReport(event.report);
        } else if (event.type === "error") {
          finished = true;
          setError(event.detail);
        }
      });
      if (!finished) throw new Error(t("apiOffline"));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  function download() {
    const blob = new Blob([report.markdown], { type: "text/markdown;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `${report.title.replace(/[^\p{L}\p{N} _-]/gu, "").trim() || "report"}.md`;
    link.click();
    URL.revokeObjectURL(link.href);
  }

  return (
    <>
      <header className="topbar no-print">
        <h1>{t("createReport")}</h1>
        <span className="muted small">{t("reportSubtitle")}</span>
      </header>

      <main className="chat">
        <div className="thread report-page">
          <form className="report-form no-print" onSubmit={generate}>
            <div
              className={`dropzone ${dragging ? "dragging" : ""}`}
              onClick={() => inputRef.current?.click()}
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragging(false);
                addFiles(e.dataTransfer.files);
              }}
            >
              <strong>{t("dropFiles")}</strong>
              <span className="muted small">{t("dropHint")}</span>
              <input
                ref={inputRef}
                type="file"
                multiple
                accept={ACCEPT}
                hidden
                aria-label={t("files")}
                onChange={(e) => {
                  addFiles(e.target.files);
                  e.target.value = "";
                }}
              />
            </div>

            {files.length > 0 && (
              <ul className="file-list">
                {files.map((f) => (
                  <li key={f.name}>
                    <span className="doc-icon">{f.name.split(".").pop().toUpperCase()}</span>
                    <span className="doc-name">{f.name}</span>
                    <span className="muted small">{Math.max(1, Math.round(f.size / 1024))} KB</span>
                    <button
                      type="button"
                      className="link"
                      aria-label={t("removeFile", { name: f.name })}
                      onClick={() => setFiles((all) => all.filter((x) => x !== f))}
                    >
                      {t("remove")}
                    </button>
                  </li>
                ))}
              </ul>
            )}

            <div className="form-row">
              <input
                className="field"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder={t("reportTitlePlaceholder")}
                aria-label={t("reportTitle")}
              />
              <select
                className="field"
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                aria-label={t("reportLanguage")}
              >
                {Object.entries(LANGUAGES).map(([code, name]) => (
                  <option key={code} value={code}>
                    {name}
                  </option>
                ))}
              </select>
              <button type="submit" disabled={!files.length || loading}>
                {loading ? t("generating") : t("generate")}
              </button>
            </div>

            {loading && (
              <div className="progress" role="status">
                {progress && (
                  <>
                    <div className="progress-bar" aria-hidden="true">
                      <span style={{ width: `${(progress.step / progress.total) * 100}%` }} />
                    </div>
                    <strong>
                      {progress.step}/{progress.total} · {progress.message}
                    </strong>
                  </>
                )}
                <span className="muted small">{t("working", { seconds: elapsed })}</span>
              </div>
            )}
            {error && (
              <div className="error" role="alert">
                {error}
              </div>
            )}
          </form>

          {report && (
            <article className="report" data-testid="report">
              <div className="report-actions no-print">
                <button type="button" className="secondary" onClick={download}>
                  {t("downloadMd")}
                </button>
                <button type="button" className="secondary" onClick={() => window.print()}>
                  {t("print")}
                </button>
              </div>
              {report.warnings.map((w) => (
                <div key={w} className="warning" role="note">
                  ⚠ {w}
                </div>
              ))}
              <Markdown remarkPlugins={[remarkGfm]}>{report.markdown}</Markdown>
              {report.charts.length > 0 && (
                <section className="charts">
                  <h2>{t("charts")}</h2>
                  {report.charts.map((c) => (
                    <img key={c.title} src={`data:image/png;base64,${c.png}`} alt={t("chart", { title: c.title })} />
                  ))}
                </section>
              )}
            </article>
          )}
        </div>
      </main>
    </>
  );
}
