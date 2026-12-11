export const json = (body, status = 200) => ({
  status,
  contentType: "application/json",
  body: JSON.stringify(body),
});

/** A server-sent-events response, like /api/ask/stream and /api/reports/stream. */
export const sse = (events) => ({
  status: 200,
  contentType: "text/event-stream",
  body: events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""),
});

/** Stream an answer token by token, then finish with sources. */
export const answer = (text, sources = []) =>
  sse([...text.match(/.{1,4}/gs).map((t) => ({ type: "token", text: t })), { type: "done", answer: text, sources }]);

export const doc = (source, chunks, access = "public", has_images = false) => ({ source, chunks, access, has_images });

export const USERS = {
  lena: { id: "lena", name: "Lena Schmidt", department: "IT", roles: ["admin"] },
  anna: { id: "anna", name: "Anna Becker", department: "Personal", roles: ["hr"] },
  gast: { id: "gast", name: "Gast", department: "", roles: [] },
};

export const CONFIG = {
  name: "Nordlicht Optics (fiktiv)",
  examples: { en: ["How do I request VPN access?", "What is the warranty?"], id: ["Berapa lama garansinya?"] },
  login_hint: { en: "Demo accounts: lena, anna – password demo", id: "Akun demo: lena, anna – kata sandi demo" },
};

/** Mock /api/config and start the page already signed in as `user`. */
export async function signedIn(page, user = "lena", lang = "en") {
  await page.route("**/api/config", (route) => route.fulfill(json(CONFIG)));
  await page.addInitScript(
    ([session, language]) => {
      if (!sessionStorage.getItem("e2e-started")) {
        sessionStorage.setItem("e2e-started", "1");
        localStorage.setItem("knowledge-assistant.session", JSON.stringify(session));
        localStorage.setItem("knowledge-assistant.lang", JSON.stringify(language));
      }
    },
    [{ token: `token-${user}`, user: USERS[user] }, lang],
  );
}
