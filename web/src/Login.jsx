import { useState } from "react";
import { api } from "./api.js";
import { LANGUAGES } from "./i18n.js";

export default function Login({ config, lang, setLang, t, notice, onLogin }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onLogin(await api("/login", { method: "POST", body: JSON.stringify({ username, password }) }));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const hint = config?.login_hint?.[lang] ?? config?.login_hint?.en;

  return (
    <div className="login-page">
      <form className="login-card" onSubmit={submit}>
        <div className="brand">
          <span className="logo">KA</span>
          <span>{config?.name ?? "Knowledge Assistant"}</span>
        </div>
        <h1>{t("signIn")}</h1>
        {notice && <p className="warning">{notice}</p>}
        <label>
          <span>{t("username")}</span>
          <input className="field" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus />
        </label>
        <label>
          <span>{t("password")}</span>
          <input
            className="field"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
          />
        </label>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" disabled={busy || !username || !password}>
          {busy ? t("signingIn") : t("signIn")}
        </button>
        {hint && <p className="muted small">{hint}</p>}
        <LanguagePicker lang={lang} setLang={setLang} t={t} />
      </form>
    </div>
  );
}

export function LanguagePicker({ lang, setLang, t }) {
  return (
    <label className="language-picker">
      <span className="small muted">{t("language")}</span>
      <select value={lang} onChange={(e) => setLang(e.target.value)} aria-label={t("language")}>
        {Object.entries(LANGUAGES).map(([code, name]) => (
          <option key={code} value={code}>
            {name}
          </option>
        ))}
      </select>
    </label>
  );
}
