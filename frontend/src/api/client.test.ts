import { afterEach, describe, expect, it, vi } from "vitest";

import { makeTrace } from "../test/fixtures";
import { ApiError, api, buildQuery } from "./client";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function stubFetch(response: Response) {
  const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(response));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function stubFetchFailure(reason: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>(() => Promise.reject(reason as Error)),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("buildQuery", () => {
  it("drops empty values and encodes the rest", () => {
    expect(
      buildQuery({ status: "failed", q: "ACC 10432 & more", source: undefined, tag: "" }),
    ).toBe("?status=failed&q=ACC+10432+%26+more");
    expect(buildQuery({ offset: 0, limit: 25 })).toBe("?offset=0&limit=25");
    expect(buildQuery({})).toBe("");
  });
});

describe("api", () => {
  it("posts a playground triage request with the chosen prompt version", async () => {
    const trace = makeTrace();
    const fetchMock = stubFetch(jsonResponse(trace));

    const result = await api.triage({ input: trace.input, promptVersion: "triage-v3" });

    expect(result).toEqual(trace);
    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(url).toBe("/api/triage");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(init?.body as string)).toEqual({
      input: trace.input,
      prompt_version: "triage-v3",
      source: "playground",
    });
    expect(new Headers(init?.headers).get("Content-Type")).toBe("application/json");
  });

  it("builds trace and comparison URLs from their parameters", async () => {
    const fetchMock = stubFetch(jsonResponse({ items: [], total: 0, limit: 25, offset: 50 }));
    await api.listTraces({ status: "failed", failure_tag: "missed_escalation", offset: 50 });
    expect(fetchMock.mock.calls[0]?.[0]).toBe(
      "/api/traces?status=failed&failure_tag=missed_escalation&offset=50",
    );

    const compareMock = stubFetch(jsonResponse({}));
    await api.compare("base/1", "cand 2");
    expect(compareMock.mock.calls[0]?.[0]).toBe(
      "/api/evals/compare?baseline_run_id=base%2F1&candidate_run_id=cand+2",
    );
  });

  it("raises the API's error detail", async () => {
    stubFetch(jsonResponse({ detail: "Unknown prompt version 'triage-v9'." }, 404));
    const error = await api.getTrace("missing").catch((reason: unknown) => reason);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 404, message: "Unknown prompt version 'triage-v9'." });
  });

  it("summarises request validation errors", async () => {
    const detail = [
      { loc: ["body", "input", "body"], msg: "String should have at least 1 character" },
      { loc: ["body", "input", "channel"], msg: "Input should be 'email' or 'chat'" },
    ];
    stubFetch(jsonResponse({ detail }, 422));
    await expect(api.listPrompts()).rejects.toThrow(
      "input.body: String should have at least 1 character; input.channel: Input should be 'email' or 'chat'",
    );
  });

  it("falls back to the status code when the error body is not JSON", async () => {
    stubFetch(new Response("<html>Bad gateway</html>", { status: 502 }));
    await expect(api.health()).rejects.toThrow("Request failed with status 502");
  });

  it("reports an unreachable backend", async () => {
    stubFetchFailure(new TypeError("Failed to fetch"));
    await expect(api.health()).rejects.toMatchObject({
      status: 0,
      message: "Cannot reach the API. Is the backend running?",
    });
  });

  it("lets aborts propagate so callers can ignore them", async () => {
    stubFetchFailure(new DOMException("Aborted", "AbortError"));
    await expect(api.health()).rejects.toMatchObject({ name: "AbortError" });
  });
});
