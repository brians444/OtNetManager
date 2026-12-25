"use client";

import { useEffect, useRef, useCallback } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { getApiUrl } from "@/lib/config";

const WS_RECONNECT_DELAY = 5000;
const WS_KEEPALIVE_INTERVAL = 30000;

export function useWebSocket(topics: string[]) {
  const queryClient = useQueryClient();
  const wsRef = useRef<WebSocket | null>(null);
  const keepaliveRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const reconnectRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const connectRef = useRef<() => void>(() => {});

  const handleMessage = useCallback((event: MessageEvent) => {
    if (event.data === "pong") return;

    try {
      const message = JSON.parse(event.data);

      switch (message.type) {
        case "device_status_update":
          queryClient.invalidateQueries({ queryKey: ["monitoring"] });
          break;
        case "stats_update":
          queryClient.invalidateQueries({ queryKey: ["dashboard"] });
          break;
        case "alert_created":
          queryClient.invalidateQueries({ queryKey: ["alerts"] });
          queryClient.invalidateQueries({ queryKey: ["dashboard", "alerts-summary"] });
          break;
      }
    } catch {
      // Ignore non-JSON messages
    }
  }, [queryClient]);

  const cleanup = useCallback(() => {
    if (keepaliveRef.current) {
      clearInterval(keepaliveRef.current);
      keepaliveRef.current = null;
    }
  }, []);

  const connect = useCallback(() => {
    const token = localStorage.getItem("access_token");
    if (!token) return;

    const apiUrl = getApiUrl();
    // El esquema del WS sigue al del backend, no al de la pagina
    // (frontend en http y backend en https es la config por defecto).
    const protocol = apiUrl.startsWith("https://") ? "wss:" : "ws:";
    const wsHost = apiUrl.replace(/^https?:\/\//, "").replace(/\/$/, "");
    const topicsParam = topics.join(",");
    const url = `${protocol}//${wsHost}/ws?token=${encodeURIComponent(token)}&topics=${encodeURIComponent(topicsParam)}`;

    try {
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        // Start keepalive
        keepaliveRef.current = setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send("ping");
          }
        }, WS_KEEPALIVE_INTERVAL);
      };

      ws.onmessage = handleMessage;

      ws.onclose = () => {
        cleanup();
        // Auto-reconnect
        reconnectRef.current = setTimeout(() => connectRef.current(), WS_RECONNECT_DELAY);
      };

      ws.onerror = () => {
        ws.close();
      };
    } catch {
      // Reconnect on error
      reconnectRef.current = setTimeout(() => connectRef.current(), WS_RECONNECT_DELAY);
    }
  }, [topics, handleMessage, cleanup]);

  useEffect(() => {
    connectRef.current = connect;
  });

  useEffect(() => {
    connect();

    return () => {
      cleanup();
      if (reconnectRef.current) {
        clearTimeout(reconnectRef.current);
      }
      if (wsRef.current) {
        wsRef.current.onclose = null; // Prevent reconnect on unmount
        wsRef.current.close();
      }
    };
  }, [connect, cleanup]);
}
