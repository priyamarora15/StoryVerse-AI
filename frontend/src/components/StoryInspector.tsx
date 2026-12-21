"use client";

import { useState } from "react";
import {
  Activity,
  Backpack,
  Brain,
  ChevronDown,
  ChevronRight,
  Compass,
  Cpu,
  GitCommit,
  KeyRound,
  Package,
  Shield,
} from "lucide-react";
import type { SessionInspectorData } from "@/types/story";

interface StoryInspectorProps {
  inspector: SessionInspectorData | null;
  loading: boolean;
}

function getItemIcon(itemName: string) {
  if (itemName.toLowerCase().includes("key")) {
    return <KeyRound className="w-3 h-3 text-gold shrink-0" />;
  }
  return <Package className="w-3 h-3 text-violet-300 shrink-0" />;
}

export function StoryInspector({ inspector, loading }: StoryInspectorProps) {
  const [analyticsOpen, setAnalyticsOpen] = useState(true);

  if (loading && !inspector) {
    return (
      <div className="p-4 space-y-3 text-xs text-slate-400">
        <div className="h-4 w-32 bg-slate-800/70 rounded animate-pulse" />
        <div className="h-20 bg-slate-800/50 rounded animate-pulse" />
        <div className="h-24 bg-slate-800/50 rounded animate-pulse" />
      </div>
    );
  }

  if (!inspector) {
    return (
      <div className="p-4 text-xs text-slate-500">
        Story intelligence will appear once a session is active.
      </div>
    );
  }

  const state = inspector.state_data;
  const charEntries = Object.entries(state.character_states ?? {});
  const itemOwners = state.item_owners ?? {};
  const billedCost = inspector.billed_cost_usd ?? null;
  const estCost = inspector.estimated_only_cost_usd ?? null;
  const totalCost = inspector.total_estimated_cost_usd ?? null;

  return (
    <div className="p-4 space-y-5 text-xs">
      {/* Section 1: Story Memory */}
      <section className="space-y-3">
        <div className="flex items-center justify-between border-b border-slate-800/80 pb-2">
          <div className="flex items-center gap-2 text-gold font-semibold tracking-wider uppercase text-[11px]">
            <Brain className="w-3.5 h-3.5" />
            <span>Story Memory</span>
          </div>
          <span className="px-2 py-0.5 rounded bg-slate-800/90 text-gold font-mono text-[10px]">
            v{inspector.state_version}
          </span>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <div className="rounded-lg bg-midnight/90 border border-slate-800/80 p-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500">Chapter</div>
            <div className="mt-0.5 text-sm font-semibold text-slate-100">
              {state.chapter ?? 1}
            </div>
          </div>
          <div className="rounded-lg bg-midnight/90 border border-slate-800/80 p-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 flex items-center gap-1">
              <Compass className="w-3 h-3 text-gold" /> Location
            </div>
            <div
              className="mt-0.5 text-xs font-medium text-slate-100 break-words"
              title={state.location}
            >
              {state.location}
            </div>
          </div>
        </div>

        {/* Inventory */}
        <div className="rounded-lg bg-midnight/90 border border-slate-800/80 p-3 space-y-2">
          <div className="text-[10px] uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
            <Backpack className="w-3 h-3 text-violetaccent" /> Player Inventory
          </div>
          {state.inventory && state.inventory.length > 0 ? (
            <div className="flex flex-wrap gap-1.5">
              {state.inventory.map((item) => (
                <span
                  key={item}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-violetaccent/15 border border-violetaccent/30 text-violet-100 text-[11px]"
                >
                  {getItemIcon(item)}
                  <span>{item}</span>
                </span>
              ))}
            </div>
          ) : (
            <div className="text-slate-500 italic">Empty</div>
          )}
          {Object.entries(itemOwners)
            .filter(([, owner]) => owner !== "Player")
            .map(([item, owner]) => (
              <div
                key={item}
                className="flex items-center gap-1.5 text-[11px] text-amber-300/90 pt-0.5"
              >
                {getItemIcon(item)}
                <span>
                  {item} → held by <strong className="font-medium">{owner}</strong>
                </span>
              </div>
            ))}
        </div>

        {/* Character Relationships */}
        {charEntries.length > 0 && (
          <div className="rounded-lg bg-midnight/90 border border-slate-800/80 p-3 space-y-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
              <Shield className="w-3 h-3 text-gold" /> Relationships
            </div>
            <div className="space-y-2.5">
              {charEntries.map(([name, info]) => (
                <div key={name} className="space-y-1">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="text-slate-200 font-medium">{name}</span>
                    <span className="text-slate-400 font-mono">{info.trust}/100</span>
                  </div>
                  <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-violet-500 to-amber-400 transition-all duration-300"
                      style={{ width: `${Math.max(0, Math.min(100, info.trust))}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Active Objectives */}
        {state.active_quests && state.active_quests.length > 0 && (
          <div className="rounded-lg bg-midnight/90 border border-slate-800/80 p-3 space-y-1.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500">
              Active Objectives
            </div>
            <ul className="space-y-1.5 text-slate-300 leading-snug">
              {state.active_quests.map((q) => (
                <li key={q} className="flex items-start gap-1.5">
                  <span className="text-gold mt-0.5">•</span>
                  <span>{q}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Key Decisions & Recent Events */}
        {(state.player_decisions?.length > 0 || inspector.recent_events.length > 0) && (
          <div className="rounded-lg bg-midnight/90 border border-slate-800/80 p-3 space-y-1.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
              <GitCommit className="w-3 h-3 text-slate-400" /> Recent Decisions & Events
            </div>
            <ul className="space-y-1.5 text-[11px] text-slate-300 leading-snug">
              {inspector.recent_events.slice(0, 5).map((ev) => (
                <li key={ev.id} className="flex items-start gap-1.5">
                  <span className="text-violet-400 mt-0.5">›</span>
                  <span>{ev.description}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      {/* Section 2: Collapsible Engine Performance */}
      <section className="space-y-2.5">
        <button
          type="button"
          onClick={() => setAnalyticsOpen((v) => !v)}
          className="w-full flex items-center justify-between border-b border-slate-800/80 pb-2 text-left focus:outline-none"
        >
          <div className="flex items-center gap-2 text-violet-300 font-semibold tracking-wider uppercase text-[11px]">
            <Cpu className="w-3.5 h-3.5" />
            <span>Engine Performance</span>
          </div>
          <div className="flex items-center gap-2">
            <span
              className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${
                inspector.is_mock_mode
                  ? "bg-amber-500/15 text-amber-300 border border-amber-500/30"
                  : "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
              }`}
            >
              {inspector.is_mock_mode ? "Mock Mode" : "Live AI"}
            </span>
            {analyticsOpen ? (
              <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
            ) : (
              <ChevronRight className="w-3.5 h-3.5 text-slate-400" />
            )}
          </div>
        </button>

        {analyticsOpen && (
          <div className="space-y-2.5">
            <div className="rounded-lg bg-midnight/90 border border-slate-800/80 p-3 space-y-2 text-[11px]">
              <div className="space-y-0.5 border-b border-slate-800/70 pb-2">
                <div className="flex justify-between">
                  <span className="text-slate-500">Provider</span>
                  <span className="text-slate-200 font-mono">{inspector.provider}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-slate-500 shrink-0">Model</span>
                  <span className="text-slate-200 font-mono text-right break-all">
                    {inspector.model}
                  </span>
                </div>
              </div>

              <div className="flex justify-between">
                <span className="text-slate-500">Total Messages</span>
                <span className="text-slate-200 font-mono">{inspector.total_messages}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Recent Context Window</span>
                <span className="text-slate-200 font-mono">
                  {inspector.recent_context_window} msgs
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Summarized History</span>
                <span className="text-slate-200 font-mono">
                  {inspector.summarized_message_count} msgs
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Tokens (In / Cached / Out)</span>
                <span className="text-slate-200 font-mono">
                  {inspector.total_input_tokens} / {inspector.total_cached_input_tokens ?? 0} /{" "}
                  {inspector.total_output_tokens}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500 flex items-center gap-1">
                  <Activity className="w-3 h-3" /> Last TTFT / Latency
                </span>
                <span className="text-slate-200 font-mono">
                  {inspector.last_ttft_ms !== null ? `${inspector.last_ttft_ms}ms` : "—"} /{" "}
                  {inspector.last_latency_ms !== null ? `${inspector.last_latency_ms}ms` : "—"}
                </span>
              </div>

              <div className="pt-1 border-t border-slate-800/70 space-y-1">
                {billedCost !== null && (
                  <div className="flex justify-between">
                    <span className="text-slate-500">Billed Cost (Provider)</span>
                    <span className="text-emerald-300 font-mono">
                      ${billedCost.toFixed(5)}
                    </span>
                  </div>
                )}
                {(estCost !== null || totalCost !== null) && (
                  <div className="flex justify-between">
                    <span className="text-slate-500">Estimated Cost</span>
                    <span className="text-amber-300 font-mono">
                      ${(estCost ?? totalCost ?? 0).toFixed(5)}
                    </span>
                  </div>
                )}
                {billedCost === null && estCost === null && totalCost === null && (
                  <div className="flex justify-between">
                    <span className="text-slate-500">Estimated Cost</span>
                    <span className="text-slate-400 font-mono">Not configured</span>
                  </div>
                )}
              </div>
            </div>

            {inspector.summary_text && (
              <div className="rounded-lg bg-midnight/90 border border-slate-800/80 p-3 space-y-1">
                <div className="text-[10px] uppercase tracking-wider text-slate-500">
                  Tier 2 Rolling Summary
                </div>
                <p className="text-[11px] text-slate-400 leading-relaxed">
                  {inspector.summary_text}
                </p>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
