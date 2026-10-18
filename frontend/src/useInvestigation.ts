import { useRef, useState } from "react";
import { investigate, isFailure } from "./api";
import type { ApiFailure, InvestigationResponse } from "./types";

export type RequestStatus = "idle" | "loading" | "success" | "error";

/**
 * One investigation, shared by every screen that shows it.
 *
 * Command Center submits, Impact Radar renders, Report formats — all
 * from the same response object. Lifting it here is what lets the
 * Report be a view of a real run rather than a second request that
 * might return something different.
 *
 * The response is kept exactly as received. Nothing is normalised,
 * defaulted or re-keyed, because an invented default is how an absent
 * field turns into a confident claim.
 */
export function useInvestigation() {
  const [question, setQuestion] = useState("");
  const [status, setStatus] = useState<RequestStatus>("idle");
  const [response, setResponse] = useState<InvestigationResponse | null>(null);
  const [failure, setFailure] = useState<ApiFailure | null>(null);
  const [ranAt, setRanAt] = useState<Date | null>(null);
  const [selectedPath, setSelectedPath] = useState<number | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<string | null>(null);
  const abort = useRef<AbortController | null>(null);

  async function run(next: string) {
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;

    setQuestion(next);
    setStatus("loading");
    setFailure(null);
    setSelectedPath(null);
    setSelectedEdge(null);

    const result = await investigate(next, controller.signal);
    if (controller.signal.aborted) return;

    if (isFailure(result)) {
      setFailure(result);
      setResponse(null);
      setStatus("error");
      return;
    }
    setResponse(result);
    // Client-side only. Described as "run in this browser", never as a
    // persisted record, because nothing stores it.
    setRanAt(new Date());
    setStatus("success");
    if (result.impact_paths.length === 1) setSelectedPath(0);
  }

  return {
    question,
    setQuestion,
    status,
    response,
    failure,
    ranAt,
    selectedPath,
    setSelectedPath,
    selectedEdge,
    setSelectedEdge,
    run,
    loading: status === "loading",
  };
}

export type Investigation = ReturnType<typeof useInvestigation>;
