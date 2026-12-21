"use client";

import { useCallback, useEffect, useState } from "react";
import { CustomStoryModal } from "@/components/CustomStoryModal";
import { StoryLibrary } from "@/components/StoryLibrary";
import { StoryWorkspace } from "@/components/StoryWorkspace";
import { storyApi } from "@/lib/api";
import type { Story, StorySession, StoryStateData } from "@/types/story";

export default function HomePage() {
  const [stories, setStories] = useState<Story[]>([]);
  const [sessions, setSessions] = useState<StorySession[]>([]);
  const [sessionStates, setSessionStates] = useState<Record<string, StoryStateData>>({});
  const [activeSession, setActiveSession] = useState<StorySession | null>(null);
  const [activeStory, setActiveStory] = useState<Story | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showCustomModal, setShowCustomModal] = useState(false);

  const refreshLibrary = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [storiesData, sessionsData] = await Promise.all([
        storyApi.listStories(),
        storyApi.listSessions(),
      ]);
      setStories(storiesData);
      setSessions(sessionsData);

      // Fetch real persisted state for each saved playthrough (chapter, location, progress)
      if (sessionsData.length > 0) {
        const stateResults = await Promise.allSettled(
          sessionsData.map(async (s) => ({
            id: s.id,
            res: await storyApi.getSessionState(s.id),
          }))
        );
        const stateMap: Record<string, StoryStateData> = {};
        for (const r of stateResults) {
          if (r.status === "fulfilled") {
            stateMap[r.value.id] = r.value.res.state_data;
          }
        }
        setSessionStates(stateMap);
      } else {
        setSessionStates({});
      }

      return { storiesData, sessionsData };
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to connect to StoryVerse backend."
      );
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  const openSession = useCallback(
    async (sessionId: string, loadedStories?: Story[]) => {
      try {
        const sess = await storyApi.getSession(sessionId);
        const storyObj =
          loadedStories?.find((s) => s.id === sess.story_id) ??
          (await storyApi.getStory(sess.story_id));
        setActiveSession(sess);
        setActiveStory(storyObj);
        const url = new URL(window.location.href);
        url.searchParams.set("session", sess.id);
        window.history.replaceState({}, "", url.toString());
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to open session");
      }
    },
    []
  );

  useEffect(() => {
    (async () => {
      const res = await refreshLibrary();
      if (!res) return;
      const params = new URLSearchParams(window.location.search);
      const initialSessionId = params.get("session");
      if (initialSessionId) {
        await openSession(initialSessionId, res.storiesData);
      }
    })();
  }, [refreshLibrary, openSession]);

  const handleStartStory = async (story: Story) => {
    try {
      const sess = await storyApi.createSession(story.id);
      await refreshLibrary();
      setActiveStory(story);
      setActiveSession(sess);
      const url = new URL(window.location.href);
      url.searchParams.set("session", sess.id);
      window.history.replaceState({}, "", url.toString());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start playthrough");
    }
  };

  const handleBackToLibrary = async () => {
    setActiveSession(null);
    setActiveStory(null);
    const url = new URL(window.location.href);
    url.searchParams.delete("session");
    window.history.replaceState({}, "", url.toString());
    await refreshLibrary();
  };

  const handleSessionVersionChange = useCallback(
    (sessionId: string, version: number) => {
      setActiveSession((prev) =>
        prev && prev.id === sessionId
          ? {
              ...prev,
              current_state_version: version,
              last_played_at: new Date().toISOString(),
            }
          : prev
      );
      setSessions((prev) =>
        prev.map((s) =>
          s.id === sessionId
            ? {
                ...s,
                current_state_version: version,
                last_played_at: new Date().toISOString(),
              }
            : s
        )
      );
    },
    []
  );

  if (activeSession && activeStory) {
    return (
      <StoryWorkspace
        session={activeSession}
        story={activeStory}
        allSessions={sessions}
        onBackToLibrary={handleBackToLibrary}
        onSelectSession={(sid) => openSession(sid, stories)}
        onNewPlaythrough={handleStartStory}
        onSessionVersionChange={handleSessionVersionChange}
      />
    );
  }

  return (
    <>
      <StoryLibrary
        stories={stories}
        sessions={sessions}
        sessionStates={sessionStates}
        loading={loading}
        error={error}
        onStartStory={handleStartStory}
        onResumeSession={(sid) => openSession(sid, stories)}
        onOpenCustomModal={() => setShowCustomModal(true)}
      />
      {showCustomModal && (
        <CustomStoryModal
          onClose={() => setShowCustomModal(false)}
          onCreated={async (createdStory) => {
            setShowCustomModal(false);
            await handleStartStory(createdStory);
          }}
        />
      )}
    </>
  );
}
