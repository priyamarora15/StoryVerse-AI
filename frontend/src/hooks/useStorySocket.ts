"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { getOwnerId, WS_BASE_URL } from "@/lib/api";
import type { StoryStateData, WSEvent } from "@/types/story";

export type ConnectionStatus = "connecting" | "connected" | "reconnecting" | "disconnected";

export interface StreamingSegment {
  speaker: string;
  character_id: string | null;
  content: string;
  completed: boolean;
}

interface UseStorySocketOptions {
  sessionId: string | null;
  onTurnCompleted: (stateVersion: number, suggestedActions: string[]) => void;
  onStateUpdated: (version: number, state: StoryStateData) => void;
}

export function useStorySocket({
  sessionId,
  onTurnCompleted,
  onStateUpdated,
}: UseStorySocketOptions) {
  const [status, setStatus] = useState<ConnectionStatus>("disconnected");
  const [isMockMode, setIsMockMode] = useState<boolean>(false);
  const [isStreaming, setIsStreaming] = useState<boolean>(false);
  const [activeTurnId, setActiveTurnId] = useState<string | null>(null);
  const [streamingSegments, setStreamingSegments] = useState<StreamingSegment[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [lastFailedPayload, setLastFailedPayload] = useState<{
    client_request_id: string;
    user_input: string;
    target_character_id: string | null;
  } | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectAttemptRef = useRef<number>(0);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pendingPayloadRef = useRef<{
    client_request_id: string;
    user_input: string;
    target_character_id: string | null;
  } | null>(null);

  const onTurnCompletedRef = useRef(onTurnCompleted);
  onTurnCompletedRef.current = onTurnCompleted;
  const onStateUpdatedRef = useRef(onStateUpdated);
  onStateUpdatedRef.current = onStateUpdated;

  const connect = useCallback(() => {
    if (!sessionId) return;
    if (reconnectTimerRef.current) {
      clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }

    const ownerId = encodeURIComponent(getOwnerId());
    const url = `${WS_BASE_URL}/ws/sessions/${sessionId}?owner_id=${ownerId}`;
    setStatus(reconnectAttemptRef.current > 0 ? "reconnecting" : "connecting");

    const ws = new WebSocket(url);
    wsRef.current = ws;

    ws.onopen = () => {
      reconnectAttemptRef.current = 0;
      setStatus("connected");
      setError(null);
    };

    ws.onmessage = (event) => {
      let data: WSEvent;
      try {
        data = JSON.parse(event.data as string) as WSEvent;
      } catch {
        return;
      }

      switch (data.type) {
        case "connected":
          setIsMockMode(data.is_mock_mode);
          break;
        case "turn_started":
          setActiveTurnId(data.turn_id);
          setIsStreaming(true);
          setError(null);
          setLastFailedPayload(null);
          setStreamingSegments([]);
          break;
        case "speaker_started":
          setStreamingSegments((prev) => [
            ...prev,
            {
              speaker: data.speaker,
              character_id: data.character_id,
              content: "",
              completed: false,
            },
          ]);
          break;
        case "token":
          setStreamingSegments((prev) => {
            if (prev.length === 0) return prev;
            const updated = [...prev];
            const last = updated[updated.length - 1];
            if (last.speaker === data.speaker) {
              updated[updated.length - 1] = {
                ...last,
                content: last.content + data.text,
              };
            }
            return updated;
          });
          break;
        case "speaker_completed":
          setStreamingSegments((prev) => {
            const updated = [...prev];
            for (let i = updated.length - 1; i >= 0; i--) {
              if (updated[i].speaker === data.speaker && !updated[i].completed) {
                updated[i] = {
                  ...updated[i],
                  content: data.content,
                  completed: true,
                };
                break;
              }
            }
            return updated;
          });
          break;
        case "narrative_correction":
          setStreamingSegments(
            data.segments.map((seg) => ({
              speaker: seg.speaker,
              character_id: seg.character_id,
              content: seg.content,
              completed: true,
            }))
          );
          break;
        case "state_updated":
          onStateUpdatedRef.current(data.version, data.state);
          break;
        case "turn_completed":
          setIsStreaming(false);
          setActiveTurnId(null);
          setStreamingSegments([]);
          pendingPayloadRef.current = null;
          onTurnCompletedRef.current(data.state_version, data.suggested_actions);
          break;
        case "turn_failed":
          setIsStreaming(false);
          setActiveTurnId(null);
          setStreamingSegments([]);
          setError(data.error);
          if (pendingPayloadRef.current) {
            setLastFailedPayload(pendingPayloadRef.current);
          }
          break;
        case "turn_cancelled":
          setIsStreaming(false);
          setActiveTurnId(null);
          setStreamingSegments([]);
          pendingPayloadRef.current = null;
          break;
        case "error":
          setIsStreaming(false);
          setError(data.error);
          break;
      }
    };

    ws.onclose = () => {
      if (wsRef.current === ws) {
        wsRef.current = null;
      }
      setIsStreaming(false);
      const attempt = reconnectAttemptRef.current;
      reconnectAttemptRef.current = attempt + 1;
      const delayMs = Math.min(8000, 600 * 2 ** attempt);
      setStatus("reconnecting");
      reconnectTimerRef.current = setTimeout(() => {
        connect();
      }, delayMs);
    };

    ws.onerror = () => {
      ws.close();
    };
  }, [sessionId]);

  useEffect(() => {
    reconnectAttemptRef.current = 0;
    connect();
    return () => {
      if (reconnectTimerRef.current) {
        clearTimeout(reconnectTimerRef.current);
      }
      if (wsRef.current) {
        wsRef.current.onclose = null;
        wsRef.current.close();
        wsRef.current = null;
      }
      setStatus("disconnected");
    };
  }, [connect]);

  const submitTurn = useCallback(
    (userInput: string, targetCharacterId: string | null, existingRequestId?: string) => {
      if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
        setError("Connection is not ready. Reconnecting...");
        return null;
      }
      const clientRequestId = existingRequestId ?? crypto.randomUUID();
      const payload = {
        client_request_id: clientRequestId,
        user_input: userInput,
        target_character_id: targetCharacterId,
      };
      pendingPayloadRef.current = payload;
      setIsStreaming(true);
      setError(null);
      setLastFailedPayload(null);
      wsRef.current.send(JSON.stringify({ type: "submit_turn", ...payload }));
      return clientRequestId;
    },
    []
  );

  const cancelActiveTurn = useCallback(() => {
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN && activeTurnId) {
      wsRef.current.send(JSON.stringify({ type: "cancel_turn", turn_id: activeTurnId }));
    }
  }, [activeTurnId]);

  const retryLastTurn = useCallback(() => {
    if (!lastFailedPayload) return null;
    return submitTurn(
      lastFailedPayload.user_input,
      lastFailedPayload.target_character_id,
      lastFailedPayload.client_request_id
    );
  }, [lastFailedPayload, submitTurn]);

  return {
    status,
    isMockMode,
    isStreaming,
    streamingSegments,
    error,
    canRetry: lastFailedPayload !== null,
    submitTurn,
    cancelActiveTurn,
    retryLastTurn,
  };
}
