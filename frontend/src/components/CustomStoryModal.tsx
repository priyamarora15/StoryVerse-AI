"use client";

import { useState } from "react";
import { Plus, Trash2, X } from "lucide-react";
import { storyApi } from "@/lib/api";
import type { Story } from "@/types/story";

interface CustomStoryModalProps {
  onClose: () => void;
  onCreated: (story: Story) => void;
}

const ACCENT_OPTIONS = ["#a78bfa", "#f59e0b", "#38bdf8", "#34d399", "#f472b6"];

export function CustomStoryModal({ onClose, onCreated }: CustomStoryModalProps) {
  const [title, setTitle] = useState("");
  const [genre, setGenre] = useState("Dark Fantasy");
  const [premise, setPremise] = useState("");
  const [openingNarration, setOpeningNarration] = useState("");
  const [startingLocation, setStartingLocation] = useState("Sanctum Gate");
  const [inventoryText, setInventoryText] = useState("Lantern, Silver Compass");
  const [characters, setCharacters] = useState([
    {
      name: "Kael",
      role: "Warden",
      personality: "Stoic, watchful, and bound by an old oath.",
      motivation: "Protect the threshold from intruders.",
      speaking_style: "Measured and formal.",
      knowledge_boundary: "Knows the gate's history, not what lies beyond it.",
      initial_trust: 50,
      accent_color: ACCENT_OPTIONS[0],
    },
  ]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const addCharacter = () => {
    if (characters.length >= 6) return;
    setCharacters((prev) => [
      ...prev,
      {
        name: "",
        role: "",
        personality: "",
        motivation: "",
        speaking_style: "Direct and expressive.",
        knowledge_boundary: "",
        initial_trust: 50,
        accent_color: ACCENT_OPTIONS[prev.length % ACCENT_OPTIONS.length],
      },
    ]);
  };

  const removeCharacter = (idx: number) => {
    if (characters.length <= 1) return;
    setCharacters((prev) => prev.filter((_, i) => i !== idx));
  };

  const updateChar = (idx: number, field: string, value: string | number) => {
    setCharacters((prev) =>
      prev.map((c, i) => (i === idx ? { ...c, [field]: value } : c))
    );
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const created = await storyApi.createStory({
        title,
        genre,
        premise,
        opening_narration: openingNarration,
        starting_location: startingLocation,
        starting_inventory: inventoryText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        starting_quests: [`Explore ${startingLocation}`],
        characters,
      });
      onCreated(created);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create story");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
      <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-xl bg-midnight border border-slate-800 shadow-2xl">
        <div className="sticky top-0 z-10 flex items-center justify-between border-b border-slate-800 bg-midnight px-6 py-4">
          <h2 className="font-serif text-xl font-semibold text-gold">
            Craft a Custom Story World
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
            aria-label="Close modal"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-5 text-sm">
          {error && (
            <div className="rounded-md border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-300">
              {error}
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label className="block space-y-1">
              <span className="text-xs text-slate-400">Story Title *</span>
              <input
                required
                minLength={2}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g., The Obsidian Lighthouse"
                className="w-full rounded-md border border-slate-700 bg-obsidian px-3 py-2 text-slate-100 focus:border-violetaccent focus:outline-none"
              />
            </label>
            <label className="block space-y-1">
              <span className="text-xs text-slate-400">Genre</span>
              <input
                required
                value={genre}
                onChange={(e) => setGenre(e.target.value)}
                className="w-full rounded-md border border-slate-700 bg-obsidian px-3 py-2 text-slate-100 focus:border-violetaccent focus:outline-none"
              />
            </label>
          </div>

          <label className="block space-y-1">
            <span className="text-xs text-slate-400">World & Premise *</span>
            <textarea
              required
              minLength={10}
              rows={2}
              value={premise}
              onChange={(e) => setPremise(e.target.value)}
              placeholder="Describe the setting, central mystery, and stakes..."
              className="w-full rounded-md border border-slate-700 bg-obsidian px-3 py-2 text-slate-100 focus:border-violetaccent focus:outline-none"
            />
          </label>

          <label className="block space-y-1">
            <span className="text-xs text-slate-400">Opening Situation *</span>
            <textarea
              required
              minLength={10}
              rows={3}
              value={openingNarration}
              onChange={(e) => setOpeningNarration(e.target.value)}
              placeholder="Set the first scene the player sees upon entering..."
              className="w-full rounded-md border border-slate-700 bg-obsidian px-3 py-2 text-slate-100 focus:border-violetaccent focus:outline-none"
            />
          </label>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <label className="block space-y-1">
              <span className="text-xs text-slate-400">Starting Location</span>
              <input
                required
                value={startingLocation}
                onChange={(e) => setStartingLocation(e.target.value)}
                className="w-full rounded-md border border-slate-700 bg-obsidian px-3 py-2 text-slate-100 focus:border-violetaccent focus:outline-none"
              />
            </label>
            <label className="block space-y-1">
              <span className="text-xs text-slate-400">Starting Inventory (comma-separated)</span>
              <input
                value={inventoryText}
                onChange={(e) => setInventoryText(e.target.value)}
                className="w-full rounded-md border border-slate-700 bg-obsidian px-3 py-2 text-slate-100 focus:border-violetaccent focus:outline-none"
              />
            </label>
          </div>

          <div className="space-y-3 pt-2 border-t border-slate-800">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                Characters ({characters.length})
              </span>
              <button
                type="button"
                onClick={addCharacter}
                className="inline-flex items-center gap-1 rounded-md border border-slate-700 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-800"
              >
                <Plus className="w-3.5 h-3.5" /> Add Character
              </button>
            </div>

            {characters.map((char, idx) => (
              <div
                key={idx}
                className="rounded-lg border border-slate-800 bg-obsidian/80 p-3.5 space-y-2.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-violet-300">
                    Character {idx + 1}
                  </span>
                  {characters.length > 1 && (
                    <button
                      type="button"
                      onClick={() => removeCharacter(idx)}
                      className="text-slate-500 hover:text-red-400"
                      aria-label="Remove character"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  )}
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <input
                    required
                    placeholder="Name"
                    value={char.name}
                    onChange={(e) => updateChar(idx, "name", e.target.value)}
                    className="rounded border border-slate-700 bg-midnight px-2.5 py-1.5 text-xs text-slate-100"
                  />
                  <input
                    required
                    placeholder="Role (e.g., Archivist)"
                    value={char.role}
                    onChange={(e) => updateChar(idx, "role", e.target.value)}
                    className="rounded border border-slate-700 bg-midnight px-2.5 py-1.5 text-xs text-slate-100"
                  />
                </div>
                <input
                  required
                  placeholder="Personality & traits"
                  value={char.personality}
                  onChange={(e) => updateChar(idx, "personality", e.target.value)}
                  className="w-full rounded border border-slate-700 bg-midnight px-2.5 py-1.5 text-xs text-slate-100"
                />
                <input
                  required
                  placeholder="Motivation"
                  value={char.motivation}
                  onChange={(e) => updateChar(idx, "motivation", e.target.value)}
                  className="w-full rounded border border-slate-700 bg-midnight px-2.5 py-1.5 text-xs text-slate-100"
                />
              </div>
            ))}
          </div>

          <div className="flex justify-end gap-3 pt-3 border-t border-slate-800">
            <button
              type="button"
              onClick={onClose}
              className="rounded-md border border-slate-700 px-4 py-2 text-xs text-slate-300 hover:bg-slate-800"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-md bg-violetaccent px-4 py-2 text-xs font-medium text-white hover:bg-violet-500 disabled:opacity-50"
            >
              {submitting ? "Creating..." : "Create & Play"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
