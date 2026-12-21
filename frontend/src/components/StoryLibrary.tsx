"use client";

import { BookOpen, Clock, Compass, Play, Plus, Sparkles, Users } from "lucide-react";
import type { Story, StorySession, StoryStateData } from "@/types/story";

interface StoryLibraryProps {
  stories: Story[];
  sessions: StorySession[];
  sessionStates: Record<string, StoryStateData>;
  loading: boolean;
  error: string | null;
  onStartStory: (story: Story) => void;
  onResumeSession: (sessionId: string) => void;
  onOpenCustomModal: () => void;
}

function getStoryArtworkByTitle(title: string): string {
  if (title.toLowerCase().includes("drowned archive")) {
    return "/art/drowned-archive-hero.jpg";
  }
  return "/art/custom-world-fallback.jpg";
}

function formatRelativeTime(isoDate: string): string {
  const diffMs = Date.now() - new Date(isoDate).getTime();
  const mins = Math.max(0, Math.floor(diffMs / 60000));
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days === 1) return "Yesterday";
  if (days < 7) return `${days}d ago`;
  return new Date(isoDate).toLocaleDateString();
}

const RUN_ACCENTS = [
  "border-t-gold/60",
  "border-t-violet-400/60",
  "border-t-sky-400/60",
  "border-t-emerald-400/60",
];

export function StoryLibrary({
  stories,
  sessions,
  sessionStates,
  loading,
  error,
  onStartStory,
  onResumeSession,
  onOpenCustomModal,
}: StoryLibraryProps) {
  const featuredStory = stories.find((s) => s.is_template) ?? stories[0] ?? null;
  const otherStories = featuredStory
    ? stories.filter((s) => s.id !== featuredStory.id)
    : stories;

  return (
    <div className="min-h-screen bg-obsidian text-slate-100">
      <header className="sticky top-0 z-20 border-b border-slate-800/80 bg-midnight/85 backdrop-blur-md">
        <div className="mx-auto max-w-6xl px-5 sm:px-8 py-4 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-gold/40 bg-gold/10 text-gold">
              <Sparkles className="w-4 h-4" />
            </div>
            <div>
              <h1 className="font-serif text-lg sm:text-xl font-semibold tracking-wide text-slate-100">
                StoryVerse <span className="text-gold">AI</span>
              </h1>
              <p className="text-[11px] text-slate-400">
                Persistent Multi-Character Interactive Fiction
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onOpenCustomModal}
            className="inline-flex items-center gap-2 rounded-lg bg-violetaccent px-4 py-2 text-xs font-medium text-white shadow-sm hover:bg-violet-500 transition-colors focus:outline-none focus:ring-2 focus:ring-violet-400"
          >
            <Plus className="w-4 h-4" />
            New Custom Story
          </button>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-5 sm:px-8 py-7 space-y-9">
        {error && (
          <div className="rounded-lg border border-red-500/40 bg-red-500/10 p-4 text-sm text-red-300">
            {error}
          </div>
        )}

        {/* Cinematic Featured Story Hero Banner */}
        {!loading && featuredStory && (
          <section className="relative overflow-hidden rounded-2xl border border-slate-800/90 bg-midnight shadow-2xl min-h-[320px] flex items-center">
            <img
              src={getStoryArtworkByTitle(featuredStory.title)}
              alt={featuredStory.title}
              className="absolute inset-0 h-full w-full object-cover object-center opacity-95"
            />
            {/* Dark gradient primarily behind the text on the left, keeping right artwork visible */}
            <div className="absolute inset-0 bg-gradient-to-r from-obsidian/95 via-obsidian/80 via-45% to-transparent" />
            <div className="absolute inset-0 bg-gradient-to-t from-obsidian/70 via-transparent to-transparent sm:hidden" />

            <div className="relative z-10 p-6 sm:p-10 max-w-xl space-y-4">
              <div className="flex flex-wrap items-center gap-2.5">
                <span className="rounded-full border border-gold/50 bg-obsidian/75 px-3 py-0.5 text-[11px] font-medium uppercase tracking-wider text-gold backdrop-blur-sm">
                  Featured World
                </span>
                <span className="rounded-full border border-violet-400/40 bg-obsidian/75 px-3 py-0.5 text-[11px] font-medium text-violet-200 backdrop-blur-sm">
                  {featuredStory.genre}
                </span>
              </div>

              <h2 className="font-serif text-3xl sm:text-4xl font-semibold tracking-tight text-slate-50 drop-shadow-sm">
                {featuredStory.title}
              </h2>

              <p className="text-sm sm:text-[15px] leading-relaxed text-slate-200/95">
                {featuredStory.premise}
              </p>

              <div className="flex flex-wrap items-center gap-4 pt-2">
                <button
                  type="button"
                  onClick={() => onStartStory(featuredStory)}
                  className="inline-flex items-center gap-2 rounded-lg bg-gold px-5 py-2.5 text-xs font-semibold text-obsidian shadow-md hover:bg-amber-300 transition-colors focus:outline-none focus:ring-2 focus:ring-gold/60"
                >
                  <Play className="w-3.5 h-3.5 fill-current" />
                  Begin Playthrough
                </button>
                <div className="flex items-center gap-2 text-xs text-slate-200 bg-obsidian/55 px-3 py-1.5 rounded-lg backdrop-blur-sm border border-slate-700/50">
                  <Users className="w-4 h-4 text-gold" />
                  <span>
                    Featuring{" "}
                    <strong className="font-medium text-slate-50">
                      {featuredStory.characters.map((c) => c.name).join(" & ")}
                    </strong>
                  </span>
                </div>
              </div>
            </div>
          </section>
        )}

        {/* Continue Story Section */}
        {sessions.length > 0 && (
          <section className="space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-gold">
                <Clock className="w-4 h-4" />
                <h2>Continue Story</h2>
              </div>
              <span className="text-[11px] text-slate-400">
                {sessions.length} saved {sessions.length === 1 ? "playthrough" : "playthroughs"}
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
              {sessions.map((sess, idx) => {
                const st = sessionStates[sess.id];
                const chapter = st?.chapter ?? 1;
                const location = st?.location ?? "Opening Scene";
                const latestEvent =
                  st?.completed_events && st.completed_events.length > 0
                    ? st.completed_events[st.completed_events.length - 1]
                    : st?.active_quests?.[0] ?? "Just begun";
                const artwork = getStoryArtworkByTitle(sess.story_title ?? sess.title);
                const runTag = sess.id.slice(0, 4).toUpperCase();
                const accentTop = RUN_ACCENTS[idx % RUN_ACCENTS.length];

                return (
                  <button
                    key={sess.id}
                    type="button"
                    onClick={() => onResumeSession(sess.id)}
                    className={`group overflow-hidden text-left rounded-xl border border-slate-800/90 border-t-2 ${accentTop} bg-midnight hover:border-gold/50 transition-all focus:outline-none focus:ring-2 focus:ring-gold/50 flex flex-col`}
                  >
                    <div className="relative h-28 w-full overflow-hidden border-b border-slate-800/80">
                      <img
                        src={artwork}
                        alt={sess.title}
                        className="h-full w-full object-cover opacity-80 group-hover:scale-105 transition-transform duration-500"
                      />
                      <div className="absolute inset-0 bg-gradient-to-t from-midnight via-midnight/40 to-transparent" />
                      <div className="absolute top-2.5 left-3 right-3 flex items-center justify-between gap-2">
                        <span className="rounded bg-obsidian/80 backdrop-blur-sm border border-slate-700/70 px-2 py-0.5 text-[10px] font-medium text-gold">
                          Chapter {chapter}
                        </span>
                        <span className="rounded bg-obsidian/80 backdrop-blur-sm border border-slate-700/70 px-2 py-0.5 font-mono text-[10px] text-slate-300">
                          Run #{runTag}
                        </span>
                      </div>
                      <div className="absolute bottom-2.5 left-3 right-3 flex items-center gap-1.5 text-[11px] text-slate-200">
                        <Compass className="w-3 h-3 text-gold shrink-0" />
                        <span className="truncate font-medium">{location}</span>
                      </div>
                    </div>

                    <div className="p-4 flex-1 flex flex-col justify-between space-y-3">
                      <div className="space-y-1">
                        <div className="text-[10px] font-medium uppercase tracking-wider text-violet-300">
                          {sess.story_genre ?? "Interactive Story"}
                        </div>
                        <h3 className="font-serif text-base font-semibold text-slate-100 group-hover:text-gold transition-colors truncate">
                          {sess.title}
                        </h3>
                        <p className="text-[11px] text-slate-400 line-clamp-2 leading-snug">
                          {latestEvent}
                        </p>
                      </div>

                      <div className="pt-2.5 border-t border-slate-800/70 flex items-center justify-between text-[11px] text-slate-400">
                        <span>Active {formatRelativeTime(sess.last_played_at)}</span>
                        <span className="inline-flex items-center gap-1 text-gold font-medium">
                          Resume <Play className="w-3 h-3 fill-current" />
                        </span>
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </section>
        )}

        {/* Custom / Additional Story Worlds */}
        {(loading || otherStories.length > 0) && (
          <section className="space-y-4">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
              <BookOpen className="w-4 h-4 text-violet-400" />
              <h2>Your Custom Worlds</h2>
            </div>

            {loading ? (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                <div className="h-56 rounded-xl bg-midnight border border-slate-800 animate-pulse" />
                <div className="h-56 rounded-xl bg-midnight border border-slate-800 animate-pulse" />
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                {otherStories.map((story) => (
                  <div
                    key={story.id}
                    className="group overflow-hidden flex flex-col justify-between rounded-xl border border-slate-800/90 bg-midnight hover:border-slate-700 transition-colors"
                  >
                    <div className="relative h-36 w-full overflow-hidden border-b border-slate-800/80">
                      <img
                        src={getStoryArtworkByTitle(story.title)}
                        alt={story.title}
                        className="h-full w-full object-cover opacity-85 group-hover:scale-105 transition-transform duration-500"
                      />
                      <div className="absolute inset-0 bg-gradient-to-t from-midnight via-midnight/35 to-transparent" />
                      <div className="absolute bottom-3 left-4 right-4 flex items-center justify-between">
                        <span className="rounded-full border border-violet-500/40 bg-obsidian/80 px-2.5 py-0.5 text-[10px] font-medium text-violet-200 backdrop-blur-sm">
                          {story.genre}
                        </span>
                        <span className="inline-flex items-center gap-1 text-[10px] text-slate-200 bg-obsidian/75 px-2.5 py-0.5 rounded-full backdrop-blur-sm">
                          <Compass className="w-3 h-3 text-gold" />
                          {story.initial_state.location}
                        </span>
                      </div>
                    </div>

                    <div className="p-5 flex-1 flex flex-col justify-between space-y-4">
                      <div className="space-y-2">
                        <h3 className="font-serif text-xl font-semibold text-slate-100">
                          {story.title}
                        </h3>
                        <p className="text-xs sm:text-sm text-slate-300 leading-relaxed line-clamp-3">
                          {story.premise}
                        </p>
                      </div>

                      <div className="pt-3 border-t border-slate-800/80 flex items-center justify-between gap-3">
                        <div className="flex items-center gap-1.5 text-xs text-slate-400 truncate">
                          <Users className="w-3.5 h-3.5 text-slate-500 shrink-0" />
                          <span className="truncate">
                            {story.characters.map((c) => c.name).join(", ")}
                          </span>
                        </div>
                        <button
                          type="button"
                          onClick={() => onStartStory(story)}
                          className="shrink-0 inline-flex items-center gap-1.5 rounded-lg border border-gold/40 bg-gold/15 px-3.5 py-1.5 text-xs font-medium text-gold hover:bg-gold/25 transition-colors focus:outline-none focus:ring-2 focus:ring-gold/50"
                        >
                          <Play className="w-3 h-3 fill-current" />
                          Begin Playthrough
                        </button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}
      </main>
    </div>
  );
}
