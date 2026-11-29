// Live job progress over Server-Sent Events (same-origin cookie). EventSource reconnects by itself and sends
// Last-Event-ID; the reducer drops anything already seen. The stream is closed after an end event.
import { useEffect, useReducer } from "react";
import { eventsUrl } from "../api/jobs";
import { END_EVENTS, EVENT_TYPES, INITIAL, reduce, type EventType, type JobEvent, type LiveJob } from "./jobEvents";

type Action = JobEvent | { type: "reset" } | { type: "lost" };

function reducer(state: LiveJob, action: Action): LiveJob {
  if (action.type === "reset") return INITIAL;
  if (action.type === "lost") return state.ended ? state : { ...state, error: "Lost contact with the job; retrying…" };
  return reduce(state.error && !state.ended ? { ...state, error: null } : state, action);
}

export function useJobEvents(jobId: string, enabled: boolean): LiveJob {
  const [state, dispatch] = useReducer(reducer, INITIAL);

  useEffect(() => {
    dispatch({ type: "reset" });
    if (!enabled || typeof EventSource === "undefined") return undefined;
    const source = new EventSource(eventsUrl(jobId));
    const handlers = EVENT_TYPES.map((type: EventType) => {
      const fn = (ev: Event) => {
        const msg = ev as MessageEvent<string>;
        const seq = msg.lastEventId ? Number(msg.lastEventId) : null;
        let data: Record<string, unknown>;
        try {
          data = JSON.parse(msg.data) as Record<string, unknown>;
        } catch {
          return;
        }
        // A heartbeat "progress" carries no id; lastEventId then repeats the previous id, so ignore it here.
        dispatch({ type, seq: type === "progress" ? null : seq, data });
        if ((END_EVENTS as readonly string[]).includes(type)) source.close();
      };
      source.addEventListener(type, fn);
      return [type, fn] as const;
    });
    source.onerror = () => {
      if (source.readyState !== EventSource.CLOSED) dispatch({ type: "lost" });
    };
    return () => {
      handlers.forEach(([type, fn]) => source.removeEventListener(type, fn));
      source.close();
    };
  }, [jobId, enabled]);

  return state;
}
