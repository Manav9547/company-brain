import type {
  AgentEvent,
  ApiFailure,
  AskResponse,
  EntitySearchResponse,
  HealthResponse,
  InvestigationResponse,
  NeighbourhoodResponse,
} from "./types";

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
    let code: string | undefined;
    try {
      const body = await response.json();
      const detail = body?.detail;
      code = typeof detail?.error === "string" ? detail.error : undefined;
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
    return { kind: "http", status: response.status, message, code };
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
    let code: string | undefined;
    try {
      const body = await response.json();
      const detail = body?.detail;
      code = typeof detail?.error === "string" ? detail.error : undefined;
      if (detail?.error === "graph_unavailable") {
        message = `The graph is unavailable: ${detail.message ?? ""}`.trim();
      } else if (typeof detail?.message === "string") {
        message = detail.message;
      }
    } catch {
      // Keep the status line; the body was not JSON.
    }
    return { kind: "http", status: response.status, message, code };
  }

  return (await response.json()) as AskResponse;
}

/**
 * Ask, reporting progress as it happens.
 *
 * Same answer as `ask`, but the tool calls arrive while they run, so
 * the seconds spent checking citations are visible instead of hidden
 * behind a spinner.
 *
 * Returns the final answer, or an `ApiFailure`. `onEvent` sees every
 * line including the last, so a caller can render progress and the
 * result from one place.
 */
export async function askStream(
  question: string,
  onEvent: (event: AgentEvent) => void,
  signal?: AbortSignal,
): Promise<AskResponse | ApiFailure> {
  let response: Response;
  try {
    response = await fetch("/api/ask/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
      signal,
    });
  } catch (error) {
    if ((error as Error)?.name === "AbortError") throw error;
    return {
      kind: "network",
      message:
        error instanceof Error
          ? `Could not reach the API: ${error.message}`
          : "Could not reach the API.",
    };
  }

  if (!response.ok || !response.body) {
    return {
      kind: "http",
      status: response.status,
      message: `${response.status} ${response.statusText}`,
    };
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let answer: AskResponse | null = null;
  let failure: ApiFailure | null = null;

  const handle = (line: string) => {
    if (!line.trim()) return;
    let event: AgentEvent;
    try {
      event = JSON.parse(line) as AgentEvent;
    } catch {
      return; // A half-written line is not an error; the next read completes it.
    }
    onEvent(event);
    if (event.type === "answer") {
      const { type: _ignored, ...rest } = event;
      answer = rest as AskResponse;
    } else if (event.type === "error") {
      failure = { kind: "http", status: 500, message: event.message };
    }
  };

  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    // The trailing fragment is an incomplete line; keep it for later.
    buffer = lines.pop() ?? "";
    lines.forEach(handle);
  }
  handle(buffer);

  if (failure) return failure;
  if (answer) return answer;
  return {
    kind: "network",
    message: "The stream ended before an answer arrived.",
  };
}

/** `GET /health`. Used for the policy and health indicators. */
export async function getHealth(
  signal?: AbortSignal,
): Promise<HealthResponse | ApiFailure> {
  try {
    const response = await fetch("/api/health", { signal });
    if (!response.ok) {
      return {
        kind: "http",
        status: response.status,
        message: `${response.status} ${response.statusText}`,
      };
    }
    return (await response.json()) as HealthResponse;
  } catch (error) {
    return {
      kind: "network",
      message:
        error instanceof Error
          ? `Could not reach the API: ${error.message}`
          : "Could not reach the API.",
    };
  }
}

/** `GET /entities/search`. Backs the Knowledge Explorer result list. */
export async function searchEntities(
  query: string,
  signal?: AbortSignal,
): Promise<EntitySearchResponse | ApiFailure> {
  try {
    const response = await fetch(
      `/api/entities/search?q=${encodeURIComponent(query)}&limit=25`,
      { signal },
    );
    if (!response.ok) {
      return {
        kind: "http",
        status: response.status,
        message: `${response.status} ${response.statusText}`,
      };
    }
    return (await response.json()) as EntitySearchResponse;
  } catch (error) {
    if ((error as Error)?.name === "AbortError") throw error;
    return { kind: "network", message: "Could not reach the API." };
  }
}

/**
 * An entity's one-hop neighbourhood, via the impact endpoint's
 * context relationships. There is no dedicated neighbourhood route,
 * so this is the honest source rather than a new invented one.
 */
export async function entityNeighbourhood(
  entityId: string,
  signal?: AbortSignal,
): Promise<NeighbourhoodResponse | ApiFailure> {
  try {
    const response = await fetch("/api/investigations/impact", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        entity_id: entityId,
        hops: 1,
        include_context: true,
      }),
      signal,
    });
    if (!response.ok) {
      return {
        kind: "http",
        status: response.status,
        message: `${response.status} ${response.statusText}`,
      };
    }
    return (await response.json()) as NeighbourhoodResponse;
  } catch (error) {
    if ((error as Error)?.name === "AbortError") throw error;
    return { kind: "network", message: "Could not reach the API." };
  }
}
