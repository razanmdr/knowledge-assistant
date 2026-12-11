let token = "";
let onUnauthorized = () => {};

export function setToken(value) {
  token = value || "";
}

/** Called when the API answers 401, e.g. after a token expired. */
export function setUnauthorizedHandler(handler) {
  onUnauthorized = handler;
}

function headers(options) {
  const isForm = options.body instanceof FormData;
  return {
    ...(isForm ? {} : { "Content-Type": "application/json" }),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...options.headers,
  };
}

async function fail(response) {
  const body = await response.json().catch(() => ({}));
  if (response.status === 401 && token) onUnauthorized();
  const detail = typeof body.detail === "string" ? body.detail : null;
  throw new Error(detail || `Request failed (${response.status})`);
}

export async function api(path, options = {}) {
  const response = await fetch(`/api${path}`, { ...options, headers: headers(options) });
  if (!response.ok) await fail(response);
  return response.json();
}

/** POST to a server-sent-events endpoint and call onEvent for every event. */
export async function stream(path, options, onEvent) {
  const response = await fetch(`/api${path}`, { method: "POST", ...options, headers: headers(options) });
  if (!response.ok) await fail(response);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let end;
    while ((end = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      const data = block
        .split("\n")
        .filter((line) => line.startsWith("data: "))
        .map((line) => line.slice(6))
        .join("\n");
      if (data) onEvent(JSON.parse(data));
    }
  }
}
