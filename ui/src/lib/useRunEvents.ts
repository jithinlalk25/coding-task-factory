import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, type FactoryEvent } from "./api";
import { emptyRun, reduce, reduceAll, settle, type RunState } from "./runState";

export type Mode = "live" | "final" | "replay";

/**
 * Event state of one run.
 * live:   load events so far, then follow the SSE stream (a refresh mid-run lands here again).
 * final:  everything applied at once.
 * replay: the same events applied over time at `speed` x real time.
 */
export function useRunEvents(runId: string, alive: boolean | undefined) {
  const [events, setEvents] = useState<FactoryEvent[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<Error>();
  const [mode, setMode] = useState<Mode>("final");
  const [live, setLive] = useState<RunState>(emptyRun);
  const eventsRef = useRef<FactoryEvent[]>([]);
  eventsRef.current = events;

  // replay
  const [pos, setPos] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(60);
  const replayState = useRef<{ pos: number; state: RunState }>({ pos: 0, state: emptyRun });

  // First load. A failure (the server restarting, a run folder not there yet) is retried a few times; a run the
  // server does not know (404) is not.
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let off = false;
    let retry: number | undefined;
    setLoaded(false);
    api.runEvents(runId, 0).then(
      (page) => {
        if (off) return;
        setError(undefined);
        setEvents(page.events);
        setLive(reduceAll(page.events));
        setPos(page.events.length);
        setLoaded(true);
      },
      (e: unknown) => {
        if (off) return;
        setError(e instanceof Error ? e : new Error(String(e)));
        if (attempt < 10 && !(e instanceof ApiError && e.status === 404)) retry = window.setTimeout(() => setAttempt((a) => a + 1), 3000);
      },
    );
    return () => {
      off = true;
      window.clearTimeout(retry);
    };
  }, [runId, attempt]);

  // Not live: pick up events appended later (a stage re-run by hand) without a reload. Only while the tab is seen.
  useEffect(() => {
    if (!loaded || mode !== "final" || alive) return;
    const id = window.setInterval(() => {
      if (document.hidden) return;
      const list = eventsRef.current;
      const last = list.length ? list[list.length - 1]!.seq : 0;
      api.runEvents(runId, last).then(
        (page) => {
          if (!page.events.length) return;
          setEvents((cur) => {
            const top = cur.length ? cur[cur.length - 1]!.seq : 0;
            const fresh = page.events.filter((e) => e.seq > top);
            return fresh.length ? [...cur, ...fresh] : cur;
          });
        },
        () => undefined,
      );
    }, 15000);
    return () => window.clearInterval(id);
  }, [loaded, mode, alive, runId]);

  useEffect(() => {
    if (loaded && alive) setMode("live");
    // The run ended while we followed it: show the final state of everything received.
    else if (loaded && alive === false && mode === "live") setMode("final");
  }, [loaded, alive, mode]);

  // Follow the stream while the run is alive.
  useEffect(() => {
    if (!loaded || mode !== "live" || !alive) return;
    const after = live.lastSeq;
    const es = new EventSource(api.runStreamUrl(runId, after));
    es.addEventListener("event", (msg) => {
      try {
        const ev = JSON.parse((msg as MessageEvent<string>).data) as FactoryEvent;
        setEvents((list) => (list.length && list[list.length - 1]!.seq >= ev.seq ? list : [...list, ev]));
        setPos((p) => p + 1);
        setLive((s) => reduce(s, ev));
      } catch {
        /* ignore a malformed line */
      }
    });
    es.addEventListener("end", () => es.close());
    return () => es.close();
    // live.lastSeq is read once when the stream opens; later events arrive through the stream.
  }, [loaded, mode, alive, runId]);

  const replayed = useMemo(() => {
    if (mode !== "replay") return null;
    const cache = replayState.current;
    if (pos >= cache.pos && cache.pos <= events.length) {
      let s = cache.state;
      for (let i = cache.pos; i < pos && i < events.length; i++) s = reduce(s, events[i]!);
      replayState.current = { pos, state: s };
      return s;
    }
    const s = reduceAll(events.slice(0, pos));
    replayState.current = { pos, state: s };
    return s;
  }, [mode, pos, events]);

  // Replay clock: wait the real gap between events divided by speed (capped so long idle gaps stay short).
  useEffect(() => {
    if (mode !== "replay" || !playing) return;
    if (pos >= events.length) {
      setPlaying(false);
      return;
    }
    const prev = events[pos - 1];
    const next = events[pos]!;
    const gap = prev ? Math.max(0, next.ts - prev.ts) : 0;
    const delay = Math.min(900, (gap * 1000) / speed);
    const id = window.setTimeout(() => {
      // Apply every event that shares this timestamp in one step.
      let p = pos + 1;
      while (p < events.length && events[p]!.ts === next.ts) p++;
      setPos(p);
    }, delay);
    return () => window.clearTimeout(id);
  }, [mode, playing, pos, events, speed]);

  const startReplay = useCallback(() => {
    replayState.current = { pos: 0, state: emptyRun };
    setPos(0);
    setMode("replay");
    setPlaying(true);
  }, []);
  const showFinal = useCallback(() => {
    setPlaying(false);
    setMode("final");
  }, []);
  const seek = useCallback((p: number) => {
    replayState.current = { pos: 0, state: emptyRun };
    setPos(p);
  }, []);
  // Play at the end of the log starts the replay over.
  const play = useCallback((on: boolean) => {
    if (on && pos >= events.length) seek(0);
    setPlaying(on);
  }, [pos, events.length, seek]);

  // A run whose process is gone without a run_finished (crash, kill -9) is settled like a finished one.
  const finalState = useMemo(() => {
    if (mode !== "final") return null;
    const s = reduceAll(events);
    return alive === false && !s.finished ? settle(s) : s;
  }, [mode, events, alive]);
  const state = mode === "live" ? live : mode === "replay" ? replayed ?? emptyRun : finalState ?? emptyRun;

  return {
    state, events, loaded, error, mode,
    replay: { pos, playing, speed, setSpeed, setPlaying: play, start: startReplay, stop: showFinal, seek },
  };
}
