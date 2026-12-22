import { API_BASE, ApiError } from "./api";

export interface StreamEvent {
  type: string;
  [key: string]: unknown;
}

/**
 * POST /api/chat and read the Server-Sent Events stream.
 * Calls onEvent for each `data: {json}` event. Throws ApiError for non-2xx replies
 * (for example 503 AI_NOT_CONFIGURED) before any stream starts.
 */
export async function streamChat(
  token: string,
  body: { message: string; conversation_id?: string | null },
  onEvent: (event: StreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/chat`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ ...body, stream: true }),
      signal,
      cache: "no-store",
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError(
      "NETWORK_ERROR",
      `Cannot reach the Twiggy Genie backend${API_BASE ? ` at ${API_BASE}` : ""}. Check that the API is running (start it on port 8000).`,
      0,
    );
  }

  if (!res.ok) {
    let code = `HTTP_${res.status}`;
    let message = `The chat request failed (HTTP ${res.status}).`;
    let details: Record<string, unknown> = {};
    try {
      const payload = (await res.json()) as { error?: { code?: string; message?: string; details?: Record<string, unknown> } };
      if (payload?.error) {
        code = payload.error.code || code;
        message = payload.error.message || message;
        details = payload.error.details || {};
      }
    } catch {
      /* keep defaults */
    }
    throw new ApiError(code, message, res.status, details);
  }
  if (!res.body) throw new ApiError("STREAM_UNAVAILABLE", "This browser cannot read a streaming reply.", 0);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary = buffer.indexOf("\n\n");
    while (boundary >= 0) {
      const chunk = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      for (const line of chunk.split("\n")) {
        if (!line.startsWith("data:")) continue;
        const raw = line.slice(5).trim();
        if (!raw) continue;
        try {
          onEvent(JSON.parse(raw) as StreamEvent);
        } catch {
          /* ignore malformed keep-alive chunks */
        }
      }
      boundary = buffer.indexOf("\n\n");
    }
  }
}
