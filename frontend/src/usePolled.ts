// Reads a path now and then at each interval, only while the page is visible, one request at a time.
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, get } from "./api";

export interface Polled<T> {
  data: T | null;
  error: ApiError | null;
  /** When the data arrived. */
  at: string | null;
  refresh: () => void;
}

interface Answer<T> {
  path: string;
  data: T | null;
  at: string | null;
  error: ApiError | null;
}

export function usePolled<T>(path: string, seconds: number): Polled<T> {
  const [answer, setAnswer] = useState<Answer<T>>({ path, data: null, at: null, error: null });
  const running = useRef<string | null>(null);
  const wanted = useRef(path);

  const refresh = useCallback(async () => {
    if (running.current === path) return;
    running.current = path;
    let data: T | null = null;
    let error: ApiError | null = null;
    try {
      data = await get<T>(path);
    } catch (e) {
      error = e instanceof ApiError ? e : new ApiError(0, "offline");
    }
    if (running.current === path) running.current = null;
    if (wanted.current !== path) return;
    // After an error the last good data stays, and the page says it is old
    const at = new Date().toISOString();
    setAnswer((last) => {
      if (data !== null) return { path, data, at, error };
      return last.path === path ? { ...last, error } : { path, data, at: null, error };
    });
  }, [path]);

  useEffect(() => {
    wanted.current = path;
    const tick = () => {
      if (!document.hidden) void refresh();
    };
    const first = setTimeout(tick, 0);
    const timer = setInterval(tick, seconds * 1000);
    document.addEventListener("visibilitychange", tick);
    return () => {
      wanted.current = "";
      clearTimeout(first);
      clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [path, seconds, refresh]);

  const current = answer.path === path;
  return {
    data: current ? answer.data : null,
    error: current ? answer.error : null,
    at: current ? answer.at : null,
    refresh: () => void refresh(),
  };
}
