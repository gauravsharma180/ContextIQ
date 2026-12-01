const BASE_URL = (import.meta.env.VITE_API_BASE_URL || "/api/v1").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(status, detail) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

const FALLBACK_MESSAGES = {
  0: "Can't reach the ContextIQ API. Check that the backend is running.",
  413: "That file is too large.",
  415: "Only PDF files are supported.",
  503: "A backend dependency is unavailable. Try again shortly.",
};

/** fetch wrapper: JSON in/out, FormData passthrough, consistent ApiError. */
export async function request(path, { method = "GET", body, signal } = {}) {
  const init = { method, signal, headers: {} };
  if (body instanceof FormData) {
    init.body = body; // browser sets multipart boundary
  } else if (body !== undefined) {
    init.body = JSON.stringify(body);
    init.headers["Content-Type"] = "application/json";
  }

  let response;
  try {
    response = await fetch(`${BASE_URL}${path}`, init);
  } catch (err) {
    if (err.name === "AbortError") throw err;
    throw new ApiError(0, FALLBACK_MESSAGES[0]);
  }

  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail =
      (data && typeof data.detail === "string" && data.detail) ||
      FALLBACK_MESSAGES[response.status] ||
      `Request failed (${response.status}).`;
    throw new ApiError(response.status, detail);
  }
  return data;
}
