import type {
  Message,
  SessionInspectorData,
  Story,
  StoryCreatePayload,
  StorySession,
} from "@/types/story";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const WS_BASE_URL =
  process.env.NEXT_PUBLIC_WS_URL ?? "ws://localhost:8000";

export function getOwnerId(): string {
  if (typeof window === "undefined") {
    return "anonymous";
  }
  const key = "storyverse_owner_id";
  let existing = window.localStorage.getItem(key);
  if (!existing) {
    existing = `player_${crypto.randomUUID().slice(0, 12)}`;
    window.localStorage.setItem(key, existing);
  }
  return existing;
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const ownerId = getOwnerId();
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      "X-Owner-Id": ownerId,
      ...(init?.headers ?? {}),
    },
    cache: "no-store",
  });

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = (await res.json()) as { error?: string; detail?: string };
      message = data.error ?? data.detail ?? message;
    } catch {
      // ignore non-JSON body
    }
    throw new Error(message);
  }

  return (await res.json()) as T;
}

export const storyApi = {
  listStories: () => apiFetch<Story[]>("/api/stories"),
  getStory: (storyId: string) => apiFetch<Story>(`/api/stories/${storyId}`),
  createStory: (payload: StoryCreatePayload) =>
    apiFetch<Story>("/api/stories", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createSession: (storyId: string, title?: string) =>
    apiFetch<StorySession>(`/api/stories/${storyId}/sessions`, {
      method: "POST",
      body: JSON.stringify({ title, owner_id: getOwnerId() }),
    }),
  listSessions: () => apiFetch<StorySession[]>("/api/sessions"),
  getSession: (sessionId: string) =>
    apiFetch<StorySession>(`/api/sessions/${sessionId}`),
  getSessionState: (sessionId: string) =>
    apiFetch<{ version: number; state_data: import("@/types/story").StoryStateData }>(
      `/api/sessions/${sessionId}/state`
    ),
  getMessages: (sessionId: string) =>
    apiFetch<Message[]>(`/api/sessions/${sessionId}/messages?limit=200&tail=true`),
  getInspector: (sessionId: string) =>
    apiFetch<SessionInspectorData>(`/api/sessions/${sessionId}/inspector`),
  cancelTurn: (sessionId: string, turnId: string) =>
    apiFetch(`/api/sessions/${sessionId}/turns/${turnId}/cancel`, {
      method: "POST",
    }),
};
