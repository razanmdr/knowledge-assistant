let currentUser = "";

/** Demo login: every request carries the selected user. In production this would be an SSO token. */
export function setUser(id) {
  currentUser = id;
}

export async function api(path, options = {}) {
  const isForm = options.body instanceof FormData;
  const response = await fetch(`/api${path}`, {
    ...options,
    headers: {
      ...(isForm ? {} : { "Content-Type": "application/json" }),
      ...(currentUser ? { "X-User": currentUser } : {}),
      ...options.headers,
    },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof body.detail === "string" ? body.detail : null;
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return body;
}
