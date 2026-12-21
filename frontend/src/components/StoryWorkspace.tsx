"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  BookMarked,
  Brain,
  ChevronLeft,
  ChevronRight,
  Compass,
  Menu,
  Plus,
  RotateCcw,
  Send,
  Sparkles,
  Square,
  Users,
  Wifi,
  WifiOff,
} from "lucide-react";
import { StoryInspector } from "@/components/StoryInspector";
import { useStorySocket } from "@/hooks/useStorySocket";
import { storyApi } from "@/lib/api";
import type {
  Message,
  SessionInspectorData,
  Story,
  StorySession,
  StoryStateData,
} from "@/types/story";

interface StoryWorkspaceProps {
  session: StorySession;
  story: Story;
  allSessions: StorySession[];
  onBackToLibrary: () => void;
  onSelectSession: (sessionId: string) => void;
  onNewPlaythrough: (story: Story) => void;
  onSessionVersionChange: (sessionId: string, version: number) => void;
}

function getCharacterPortrait(name: string): string | null {
  const lower = name.trim().toLowerCase();
  if (lower === "mira") return "/art/portrait-mira.svg";
  if (lower === "rowan") return "/art/portrait-rowan.svg";
  return null;
}

function getSceneArtwork(title: string): string {
  if (title.toLowerCase().includes("drowned archive")) {
    return "/art/drowned-archive-hero.jpg";
  }
  return "/art/custom-world-fallback.jpg";
}

function CharacterAvatar({
  name,
  accentColor,
  size = "sm",
}: {
  name: string;
  accentColor: string;
  size?: "sm" | "md";
}) {
  const portrait = getCharacterPortrait(name);
  const dim = size === "md" ? "h-8 w-8" : "h-6 w-6";
  if (portrait) {
    return (
      <img
        src={portrait}
        alt={name}
        className={`${dim} rounded-full object-cover border border-slate-700 shrink-0`}
      />
    );
  }
  return (
    <span
      className={`${dim} rounded-full flex items-center justify-center text-[11px] font-semibold text-obsidian shrink-0`}
      style={{ backgroundColor: accentColor }}
    >
      {name.slice(0, 1).toUpperCase()}
    </span>
  );
}

export function StoryWorkspace({
  session,
  story,
  allSessions,
  onBackToLibrary,
  onSelectSession,
  onNewPlaythrough,
  onSessionVersionChange,
}: StoryWorkspaceProps) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [inspector, setInspector] = useState<SessionInspectorData | null>(null);
  const [loadingInitial, setLoadingInitial] = useState(true);
  const [inputText, setInputText] = useState("");
  const [selectedCharId, setSelectedCharId] = useState<string | null>(null);
  const [suggestedActions, setSuggestedActions] = useState<string[]>([
    "Ask Mira about the sealed chamber",
    "Ask Rowan about the rising tide",
    "Give the Brass Key to Mira",
  ]);
  const [leftOpen, setLeftOpen] = useState(true);
  const [rightOpen, setRightOpen] = useState(true);
  const [mobileDrawer, setMobileDrawer] = useState<"none" | "left" | "right">("none");

  const feedEndRef = useRef<HTMLDivElement | null>(null);

  const loadSessionData = useCallback(async () => {
    try {
      const [msgs, insp] = await Promise.all([
        storyApi.getMessages(session.id),
        storyApi.getInspector(session.id),
      ]);
      setMessages(msgs);
      setInspector(insp);
      onSessionVersionChange(session.id, insp.state_version);
    } finally {
      setLoadingInitial(false);
    }
  }, [session.id, onSessionVersionChange]);

  useEffect(() => {
    setLoadingInitial(true);
    loadSessionData();
  }, [loadSessionData]);

  const handleTurnCompleted = useCallback(
    async (version: number, actions: string[]) => {
      onSessionVersionChange(session.id, version);
      if (actions.length > 0) {
        setSuggestedActions(actions);
      }
      await loadSessionData();
    },
    [session.id, onSessionVersionChange, loadSessionData]
  );

  const handleStateUpdated = useCallback(
    (version: number, state: StoryStateData) => {
      onSessionVersionChange(session.id, version);
      setInspector((prev) =>
        prev ? { ...prev, state_version: version, state_data: state } : prev
      );
    },
    [session.id, onSessionVersionChange]
  );

  const {
    status,
    isMockMode,
    isStreaming,
    streamingSegments,
    error,
    canRetry,
    submitTurn,
    cancelActiveTurn,
    retryLastTurn,
  } = useStorySocket({
    sessionId: session.id,
    onTurnCompleted: handleTurnCompleted,
    onStateUpdated: handleStateUpdated,
  });

  useEffect(() => {
    feedEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streamingSegments]);

  const handleSend = (textOverride?: string) => {
    const content = (textOverride ?? inputText).trim();
    if (!content || isStreaming) return;
    const reqId = submitTurn(content, selectedCharId);
    if (reqId) {
      const optimistic: Message = {
        id: `pending-${reqId}`,
        session_id: session.id,
        turn_id: null,
        sequence_num: messages.length + 1000,
        role: "user",
        character_id: null,
        speaker_name: "Player",
        content,
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, optimistic]);
      if (!textOverride) {
        setInputText("");
      }
    }
  };

  const charColorMap = new Map(story.characters.map((c) => [c.name, c.accent_color]));
  const selectedChar = story.characters.find((c) => c.id === selectedCharId) ?? null;
  const currentLocation =
    inspector?.state_data.location ?? story.initial_state.location ?? "Unknown";
  const currentChapter =
    inspector?.state_data.chapter ?? story.initial_state.chapter ?? 1;

  const leftSidebarContent = (
    <div className="flex h-full flex-col justify-between p-4 space-y-6 overflow-y-auto text-xs">
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <button
            type="button"
            onClick={onBackToLibrary}
            className="inline-flex items-center gap-1.5 text-slate-400 hover:text-slate-100 transition-colors"
          >
            <ArrowLeft className="w-4 h-4" /> Library
          </button>
          <button
            type="button"
            onClick={() => onNewPlaythrough(story)}
            className="inline-flex items-center gap-1 rounded-md border border-slate-700 px-2.5 py-1 text-[11px] text-slate-200 hover:bg-slate-800 transition-colors"
          >
            <Plus className="w-3 h-3" /> New Run
          </button>
        </div>

        {/* Characters */}
        <div className="space-y-2">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            <Users className="w-3.5 h-3.5 text-violet-400" /> Cast (Click to address)
          </div>
          <button
            type="button"
            onClick={() => setSelectedCharId(null)}
            className={`w-full text-left rounded-lg border px-3 py-2 transition-colors ${
              selectedCharId === null
                ? "border-gold/50 bg-gold/10 text-gold"
                : "border-slate-800 bg-obsidian/60 text-slate-300 hover:border-slate-700"
            }`}
          >
            <div className="font-medium">Scene (All Relevant)</div>
            <div className="text-[11px] text-slate-400">Natural multi-character response</div>
          </button>
          {story.characters.map((char) => {
            const active = selectedCharId === char.id;
            return (
              <button
                key={char.id}
                type="button"
                onClick={() => setSelectedCharId(active ? null : char.id)}
                className={`w-full text-left rounded-lg border px-3 py-2 transition-colors ${
                  active
                    ? "border-violetaccent bg-violetaccent/15"
                    : "border-slate-800 bg-obsidian/60 hover:border-slate-700"
                }`}
              >
                <div className="flex items-center gap-2.5">
                  <CharacterAvatar name={char.name} accentColor={char.accent_color} size="md" />
                  <div className="min-w-0">
                    <div className="font-medium text-slate-100 truncate">{char.name}</div>
                    <div className="text-[11px] text-slate-400 truncate">{char.role}</div>
                  </div>
                </div>
              </button>
            );
          })}
        </div>

        {/* Saved Playthroughs */}
        <div className="space-y-2">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            <BookMarked className="w-3.5 h-3.5 text-gold" /> Saved Playthroughs
          </div>
          <div className="space-y-1.5">
            {allSessions.map((s) => (
              <button
                key={s.id}
                type="button"
                onClick={() => {
                  onSelectSession(s.id);
                  setMobileDrawer("none");
                }}
                className={`w-full text-left rounded-md px-2.5 py-2 transition-colors ${
                  s.id === session.id
                    ? "bg-slate-800/90 text-gold font-medium border border-gold/25"
                    : "text-slate-400 hover:bg-slate-800/50 hover:text-slate-200"
                }`}
              >
                <div className="truncate">{s.title}</div>
                <div className="text-[10px] font-mono text-slate-400">
                  State v{s.current_state_version}
                </div>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex h-screen w-full overflow-hidden bg-obsidian text-slate-100">
      {/* Desktop Left Sidebar (272px) */}
      {leftOpen && (
        <aside className="hidden lg:block w-[272px] shrink-0 border-r border-slate-800/80 bg-midnight">
          {leftSidebarContent}
        </aside>
      )}

      {/* Center Story Workspace */}
      <div className="flex flex-1 flex-col min-w-0">
        {/* Top Bar with Subtle Scene Artwork */}
        <header className="relative overflow-hidden border-b border-slate-800/80 bg-midnight/95 px-4 py-3">
          <img
            src={getSceneArtwork(story.title)}
            alt=""
            className="pointer-events-none absolute inset-0 h-full w-full object-cover opacity-20"
          />
          <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-midnight via-midnight/85 to-midnight/95" />

          <div className="relative z-10 flex items-center justify-between gap-3">
            <div className="flex items-center gap-2 min-w-0">
              <button
                type="button"
                onClick={() => setMobileDrawer(mobileDrawer === "left" ? "none" : "left")}
                className="lg:hidden rounded p-1.5 text-slate-400 hover:bg-slate-800"
                aria-label="Open navigation drawer"
              >
                <Menu className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => setLeftOpen((v) => !v)}
                className="hidden lg:inline-flex rounded p-1.5 text-slate-400 hover:bg-slate-800"
                aria-label="Toggle left sidebar"
              >
                {leftOpen ? <ChevronLeft className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
              </button>

              <div className="min-w-0">
                <h1 className="font-serif text-base sm:text-lg font-semibold text-slate-100 truncate">
                  {story.title}
                </h1>
                <div className="flex items-center gap-2 text-[11px] text-slate-400">
                  <span className="text-gold font-medium">Chapter {currentChapter}</span>
                  <span>·</span>
                  <span className="inline-flex items-center gap-1 truncate">
                    <Compass className="w-3 h-3 text-gold/80" /> {currentLocation}
                  </span>
                </div>
              </div>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              {isMockMode && (
                <span className="hidden sm:inline-block rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[10px] font-medium text-amber-300">
                  Mock Mode
                </span>
              )}
              <span
                className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[10px] font-medium ${
                  status === "connected"
                    ? "bg-emerald-500/15 text-emerald-300"
                    : "bg-amber-500/15 text-amber-300"
                }`}
              >
                {status === "connected" ? (
                  <Wifi className="w-3 h-3" />
                ) : (
                  <WifiOff className="w-3 h-3" />
                )}
                <span className="hidden sm:inline capitalize">{status}</span>
              </span>

              <button
                type="button"
                onClick={() => setMobileDrawer(mobileDrawer === "right" ? "none" : "right")}
                className="lg:hidden rounded p-1.5 text-gold hover:bg-slate-800"
                aria-label="Open story inspector"
              >
                <Brain className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => setRightOpen((v) => !v)}
                className="hidden lg:inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-obsidian/60 px-2.5 py-1 text-[11px] text-slate-300 hover:bg-slate-800 transition-colors"
              >
                <Brain className="w-3.5 h-3.5 text-gold" />
                <span>Inspector</span>
              </button>
            </div>
          </div>
        </header>

        {/* Narrative Feed */}
        <div className="flex-1 overflow-y-auto px-4 sm:px-8 py-6">
          <div className="mx-auto max-w-3xl space-y-5">
            {loadingInitial ? (
              <div className="space-y-4">
                <div className="h-24 rounded-lg bg-midnight animate-pulse" />
                <div className="h-16 rounded-lg bg-midnight animate-pulse" />
              </div>
            ) : (
              messages.map((msg) => {
                if (msg.role === "user") {
                  return (
                    <div key={msg.id} className="flex justify-end">
                      <div className="max-w-[82%] rounded-2xl rounded-br-sm border border-violet-500/30 bg-slatepanel px-4 py-2.5 text-sm text-slate-100 shadow-sm">
                        {msg.content}
                      </div>
                    </div>
                  );
                }

                if (msg.role === "narrator") {
                  return (
                    <div
                      key={msg.id}
                      className="border-l-2 border-gold/65 pl-4 py-1 font-serif text-[15px] sm:text-base italic leading-relaxed text-slate-300"
                    >
                      {msg.content}
                    </div>
                  );
                }

                const color = charColorMap.get(msg.speaker_name) ?? "#818cf8";
                return (
                  <div
                    key={msg.id}
                    className="rounded-xl border border-slate-800/90 bg-midnight/95 p-4 space-y-2 shadow-sm"
                  >
                    <div className="flex items-center gap-2.5">
                      <CharacterAvatar name={msg.speaker_name} accentColor={color} size="sm" />
                      <span className="text-xs font-semibold tracking-wide" style={{ color }}>
                        {msg.speaker_name}
                      </span>
                    </div>
                    <p className="text-sm sm:text-[15px] leading-relaxed text-slate-200 pl-8">
                      {msg.content}
                    </p>
                  </div>
                );
              })
            )}

            {/* Live Streaming Indicator & Segments */}
            {isStreaming && streamingSegments.length === 0 && (
              <div className="flex items-center gap-2 text-xs text-gold/90 pl-1">
                <Sparkles className="w-3.5 h-3.5 animate-pulse" />
                <span>Weaving narrative response...</span>
              </div>
            )}

            {streamingSegments.map((seg, idx) => {
              if (seg.speaker === "Narrator") {
                return (
                  <div
                    key={`stream-${idx}`}
                    className="border-l-2 border-gold/65 pl-4 py-1 font-serif text-[15px] sm:text-base italic leading-relaxed text-slate-300"
                  >
                    {seg.content}
                    {!seg.completed && (
                      <span className="inline-block w-1.5 h-4 ml-1 bg-gold/70 animate-pulse align-middle" />
                    )}
                  </div>
                );
              }
              const color = charColorMap.get(seg.speaker) ?? "#818cf8";
              return (
                <div
                  key={`stream-${idx}`}
                  className="rounded-xl border border-slate-800/90 bg-midnight/95 p-4 space-y-2"
                >
                  <div className="flex items-center gap-2.5">
                    <CharacterAvatar name={seg.speaker} accentColor={color} size="sm" />
                    <span className="text-xs font-semibold tracking-wide" style={{ color }}>
                      {seg.speaker}
                    </span>
                    {!seg.completed && (
                      <span className="text-[10px] text-slate-500">speaking...</span>
                    )}
                  </div>
                  <p className="text-sm sm:text-[15px] leading-relaxed text-slate-200 pl-8">
                    {seg.content}
                    {!seg.completed && (
                      <span className="inline-block w-1.5 h-4 ml-1 bg-violet-400 animate-pulse align-middle" />
                    )}
                  </p>
                </div>
              );
            })}

            {error && (
              <div className="flex items-center justify-between gap-3 rounded-lg border border-red-500/40 bg-red-500/10 px-4 py-3 text-xs text-red-200">
                <span>{error}</span>
                {canRetry && (
                  <button
                    type="button"
                    onClick={retryLastTurn}
                    className="inline-flex items-center gap-1 rounded bg-red-500/20 px-2.5 py-1 font-medium text-red-100 hover:bg-red-500/30"
                  >
                    <RotateCcw className="w-3 h-3" /> Retry
                  </button>
                )}
              </div>
            )}

            <div ref={feedEndRef} />
          </div>
        </div>

        {/* Sticky Composer */}
        <div className="border-t border-slate-800/80 bg-midnight/95 px-4 sm:px-8 py-3.5">
          <div className="mx-auto max-w-3xl space-y-2.5">
            {!isStreaming && suggestedActions.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {suggestedActions.map((action) => (
                  <button
                    key={action}
                    type="button"
                    onClick={() => handleSend(action)}
                    className="rounded-full border border-slate-700/80 bg-obsidian/90 px-3 py-1 text-[11px] text-slate-300 hover:border-gold/55 hover:text-gold transition-colors"
                  >
                    {action}
                  </button>
                ))}
              </div>
            )}

            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleSend();
              }}
              className="flex items-center gap-2"
            >
              <div className="relative flex-1">
                <input
                  value={inputText}
                  onChange={(e) => setInputText(e.target.value)}
                  disabled={isStreaming}
                  placeholder={
                    selectedChar
                      ? `Speak directly to ${selectedChar.name}...`
                      : "Describe your action or speak to the scene..."
                  }
                  className="w-full rounded-xl border border-slate-700/90 bg-obsidian px-4 py-2.5 text-sm text-slate-100 placeholder:text-slate-500 focus:border-violetaccent focus:outline-none disabled:opacity-60"
                />
              </div>

              {isStreaming ? (
                <button
                  type="button"
                  onClick={cancelActiveTurn}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-red-500/40 bg-red-500/15 px-4 py-2.5 text-xs font-medium text-red-200 hover:bg-red-500/25"
                >
                  <Square className="w-3.5 h-3.5 fill-current" /> Stop
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={!inputText.trim() || status !== "connected"}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-violetaccent px-4 py-2.5 text-xs font-medium text-white hover:bg-violet-500 disabled:opacity-40 transition-colors"
                >
                  <Send className="w-3.5 h-3.5" /> Send
                </button>
              )}
            </form>
          </div>
        </div>
      </div>

      {/* Desktop Right Sidebar (324px Inspector) */}
      {rightOpen && (
        <aside className="hidden lg:block w-[324px] shrink-0 border-l border-slate-800/80 bg-obsidian overflow-y-auto">
          <StoryInspector inspector={inspector} loading={loadingInitial} />
        </aside>
      )}

      {/* Mobile Drawers */}
      {mobileDrawer !== "none" && (
        <div
          className="fixed inset-0 z-40 bg-black/75 lg:hidden flex"
          onClick={() => setMobileDrawer("none")}
        >
          <div
            className={`h-full w-80 max-w-[85vw] bg-midnight border-slate-800 overflow-y-auto ${
              mobileDrawer === "right" ? "ml-auto border-l" : "border-r"
            }`}
            onClick={(e) => e.stopPropagation()}
          >
            {mobileDrawer === "left" ? (
              leftSidebarContent
            ) : (
              <StoryInspector inspector={inspector} loading={loadingInitial} />
            )}
          </div>
        </div>
      )}
    </div>
  );
}
