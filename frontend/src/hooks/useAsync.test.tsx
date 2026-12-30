import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { useAsync } from "./useAsync";

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("useAsync", () => {
  it("moves from loading to data", async () => {
    const load = vi.fn(() => Promise.resolve("ready"));
    const { result } = renderHook(() => useAsync(load));

    expect(result.current).toMatchObject({ loading: true, data: null, error: null });
    await waitFor(() => {
      expect(result.current.data).toBe("ready");
    });
    expect(result.current.loading).toBe(false);
  });

  it("reports errors and recovers on reload", async () => {
    const load = vi
      .fn<() => Promise<string>>()
      .mockRejectedValueOnce(new Error("boom"))
      .mockResolvedValueOnce("recovered");
    const { result } = renderHook(() => useAsync(load));

    await waitFor(() => {
      expect(result.current.error?.message).toBe("boom");
    });
    expect(result.current.data).toBeNull();

    act(() => {
      result.current.reload();
    });
    expect(result.current.loading).toBe(true);
    await waitFor(() => {
      expect(result.current.data).toBe("recovered");
    });
    expect(result.current.error).toBeNull();
  });

  it("aborts the previous request and ignores its late result", async () => {
    const first = deferred<string>();
    const second = deferred<string>();
    const signals: AbortSignal[] = [];
    const loadFirst = (signal: AbortSignal) => {
      signals.push(signal);
      return first.promise;
    };
    const loadSecond = (signal: AbortSignal) => {
      signals.push(signal);
      return second.promise;
    };

    const { result, rerender } = renderHook(({ load }) => useAsync(load), {
      initialProps: { load: loadFirst },
    });
    rerender({ load: loadSecond });
    expect(signals[0]?.aborted).toBe(true);

    await act(async () => {
      second.resolve("second");
      first.resolve("first");
      await Promise.resolve();
    });
    expect(result.current.data).toBe("second");
  });

  it("keeps the previous result available while the next one loads", async () => {
    const next = deferred<string>();
    const loadFirst = () => Promise.resolve("page 1");
    const loadSecond = () => next.promise;

    const { result, rerender } = renderHook(({ load }) => useAsync(load), {
      initialProps: { load: loadFirst },
    });
    await waitFor(() => {
      expect(result.current.data).toBe("page 1");
    });

    rerender({ load: loadSecond });
    expect(result.current).toMatchObject({ loading: true, data: null, previous: "page 1" });

    await act(async () => {
      next.resolve("page 2");
      await Promise.resolve();
    });
    expect(result.current).toMatchObject({ loading: false, data: "page 2", previous: "page 2" });
  });
});
