"use client";

/**
 * Live transport for both views.
 *
 * FR-9.5 requires the board to keep updating when the WebSocket is gone, so
 * every socket here has two independent safety nets: exponential-backoff
 * reconnection, and a polling fallback that runs whenever the socket is not
 * open. The board must degrade to slower updates, never to a frozen number.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { API_URL, WS_URL, freshAccessToken } from "./api";
import type { Availability, LiveEvent, LotPlan } from "./types";

const MAX_BACKOFF_MS = 15_000;
const POLL_MS = 10_000;

export type ConnectionState = "connecting" | "open" | "polling" | "closed";

/**
 * The public availability feed. Used by /board and by the admin overview.
 *
 * Deliberately has no auth: the board runs on a screen nobody logs into, and it
 * must keep working when the auth service does not (AD-6).
 */
export function useAvailability(): {
  data: Availability | null;
  connection: ConnectionState;
} {
  const [data, setData] = useState<Availability | null>(null);
  const [connection, setConnection] = useState<ConnectionState>("connecting");
  const socketRef = useRef<WebSocket | null>(null);
  const closedRef = useRef(false);

  const poll = useCallback(async () => {
    try {
      const response = await fetch(`${API_URL}/api/public/availability`, {
        cache: "no-store",
      });
      if (response.ok) setData((await response.json()) as Availability);
    } catch {
      // Leaving the previous value in place is correct here: the freshness
      // stamp is derived from updated_at, so a stale value announces itself.
    }
  }, []);

  useEffect(() => {
    closedRef.current = false;
    let attempt = 0;
    let reconnectTimer: ReturnType<typeof setTimeout> | undefined;

    const connect = () => {
      if (closedRef.current) return;
      setConnection((current) => (current === "open" ? current : "connecting"));
      const socket = new WebSocket(`${WS_URL}/ws/public/availability`);
      socketRef.current = socket;

      socket.onopen = () => {
        attempt = 0;
        setConnection("open");
      };
      socket.onmessage = (event) => {
        setData(JSON.parse(event.data) as Availability);
      };
      socket.onerror = () => socket.close();
      socket.onclose = () => {
        socketRef.current = null;
        if (closedRef.current) return;
        setConnection("polling");
        attempt += 1;
        const delay = Math.min(MAX_BACKOFF_MS, 500 * 2 ** Math.min(attempt, 5));
        reconnectTimer = setTimeout(connect, delay);
      };
    };

    void poll();
    connect();

    // The poll runs unconditionally on its interval and simply does nothing
    // useful while the socket is healthy. A poll that has to be started on
    // failure is a poll that will not start on the failure you did not foresee.
    const pollTimer = setInterval(() => {
      if (socketRef.current?.readyState !== WebSocket.OPEN) void poll();
    }, POLL_MS);

    return () => {
      closedRef.current = true;
      clearTimeout(reconnectTimer);
      clearInterval(pollTimer);
      socketRef.current?.close();
      setConnection("closed");
    };
  }, [poll]);

  return { data, connection };
}

/**
 * The public lot plan: static geometry, fetched once and retried every 30 s
 * until it loads. No auth, like useAvailability. The board's counters work
 * without it, so a failure only hides the plan.
 */
export function useLotPlan(): LotPlan | null {
  const [plan, setPlan] = useState<LotPlan | null>(null);

  useEffect(() => {
    let cancelled = false;
    let retry: ReturnType<typeof setTimeout> | undefined;

    const load = async () => {
      try {
        const response = await fetch(`${API_URL}/api/public/lot-plan`, { cache: "no-store" });
        if (response.ok) {
          const body = (await response.json()) as LotPlan;
          if (!cancelled) setPlan(body);
          return;
        }
      } catch {
        // Retried below.
      }
      if (!cancelled) retry = setTimeout(load, 30_000);
    };

    void load();
    return () => {
      cancelled = true;
      clearTimeout(retry);
    };
  }, []);

  return plan;
}

/** The authenticated admin event stream. */
export function useAdminEvents(onEvent: (event: LiveEvent) => void): ConnectionState {
  const [connection, setConnection] = useState<ConnectionState>("connecting");
  const handlerRef = useRef(onEvent);
  handlerRef.current = onEvent;

  useEffect(() => {
    let closed = false;
    let attempt = 0;
    let socket: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    // A handshake the server refused (403) closes exactly like one that never
    // reached it (1006, no status), so after either the next attempt refreshes
    // the token rather than resend one the server may have rejected.
    let handshakeFailed = false;

    const retry = () => {
      setConnection("polling");
      attempt += 1;
      timer = setTimeout(connect, Math.min(MAX_BACKOFF_MS, 500 * 2 ** Math.min(attempt, 5)));
    };

    const connect = async () => {
      if (closed) return;
      // Read on every attempt, never captured once: an open tab outlives the
      // access token, and another tab may have refreshed it in the meantime.
      let token: string | null;
      try {
        token = await freshAccessToken(handshakeFailed);
      } catch {
        // The refresh request itself failed (API unreachable): try again later.
        if (!closed) retry();
        return;
      }
      if (closed) return;
      if (!token) {
        // No session left to refresh. The REST client's own 401 handling sends
        // the user to /login; reconnecting here could only be refused.
        setConnection("closed");
        return;
      }

      let opened = false;
      // The browser WebSocket API cannot set an Authorization header, so the
      // token travels as a query parameter. It is verified before the socket is
      // accepted, and the connection is same-origin over the LAN.
      socket = new WebSocket(`${WS_URL}/ws/admin?token=${encodeURIComponent(token)}`);
      socket.onopen = () => {
        opened = true;
        attempt = 0;
        setConnection("open");
      };
      socket.onmessage = (event) => {
        const payload = JSON.parse(event.data) as LiveEvent;
        if (payload.type === "ping") return;
        handlerRef.current(payload);
      };
      socket.onerror = () => socket?.close();
      socket.onclose = () => {
        if (closed) return;
        handshakeFailed = !opened;
        retry();
      };
    };

    void connect();
    return () => {
      closed = true;
      clearTimeout(timer);
      socket?.close();
      setConnection("closed");
    };
  }, []);

  return connection;
}

/** A ticking clock, for the board header and the "updated N s ago" line. */
export function useClock(intervalMs = 1000): Date {
  const [nowValue, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), intervalMs);
    return () => clearInterval(timer);
  }, [intervalMs]);
  return nowValue;
}
