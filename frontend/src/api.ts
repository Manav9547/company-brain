import type { ApiFailure, AskResponse, InvestigationResponse } from "./types";

/**
 * The single API call this page makes.
 *
 * A failure is returned as a typed `ApiFailure`, never as an empty
 * result. The backend already raises 503 `graph_unavailable` rather
 * than returning an empty success, and the UI must preserve that
 * distinction: "the graph is down" and "nothing depends on this" look
 * identical if an error is swallowed into an empty list.
 */
export async function investigate(
  question: string,
  signal?: AbortSignal,
): Promise<InvestigationResponse | ApiFailure> {
  let response: Response;
  try {
    response = await fetch("/api/investigations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, hops: 2, max_results: 25 }),
      signal,
    });
  } catch (error) {
    return {
      kind: "network",
      message:
        error instanceof Error
          ? `Could not reach the API: ${error.message}`
          : "Could not reach the API.",
    };
  }

  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      const detail = body?.detail;
      if (detail?.error === "graph_unavailable") {
        message = `The graph is unavailable: ${detail.message ?? ""}`.trim();
      } else if (typeof detail?.message === "string") {
        message = detail.message;
      } else if (typeof detail === "string") {
        message = detail;
      }
    } catch {
      // Keep the status line; the body was not JSON.
    }
    return { kind: "http", status: response.status, message };
  }

  return (await response.json()) as InvestigationResponse;
}

export function isFailure<T>(
  value: T | ApiFailure,
): value is ApiFailure {
  return (value as ApiFailure).kind !== undefined;
}

/**
 * Ask the agent. Slower than `investigate` -- it makes several model
 * calls -- so callers should expect seconds, not milliseconds.
 *
 * Note there is no policy or graph argument, and there must not be:
 * those are server decisions, and a client that could set them could
 * widen traversal past what the evidence policy allows.
 */
export async function ask(
  question: string,
  signal?: AbortSignal,
): Promise<AskResponse | ApiFailure> {
  let response: Response;
  try {
    response = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
      signal,
    });
  } catch (error) {
    return {
      kind: "network",
      message:
        error instanceof Error
          ? `Could not reach the API: ${error.message}`
          : "Could not reach the API.",
    };
  }

  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      const detail = body?.detail;
      if (detail?.error === "graph_unavailable") {
        message = `The graph is unavailable: ${detail.message ?? ""}`.trim();
      } else if (detail?.error === "invalid_configuration") {
        message = `Server configuration error: ${detail.message ?? ""}`.trim();
      } else if (typeof detail?.message === "string") {
        message = detail.message;
      }
    } catch {
      // Keep the status line; the body was not JSON.
    }
    return { kind: "http", status: response.status, message };
  }

  return (await response.json()) as AskResponse;
}
