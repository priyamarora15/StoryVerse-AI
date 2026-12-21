export interface Character {
  id: string;
  story_id: string;
  name: string;
  role: string;
  personality: string;
  motivation: string;
  speaking_style: string;
  knowledge_boundary: string;
  initial_trust: number;
  accent_color: string;
  created_at: string;
}

export interface CharacterStateEntry {
  location?: string;
  trust: number;
  alive: boolean;
  stance?: string;
}

export interface StoryStateData {
  chapter: number;
  location: string;
  inventory: string[];
  item_owners?: Record<string, string>;
  world_facts: string[];
  character_states: Record<string, CharacterStateEntry>;
  active_quests: string[];
  completed_events: string[];
  player_decisions: string[];
  flags: Record<string, boolean | string | number>;
}

export interface Story {
  id: string;
  title: string;
  genre: string;
  premise: string;
  opening_narration: string;
  initial_state: StoryStateData;
  is_template: boolean;
  created_at: string;
  characters: Character[];
}

export interface StoryCreatePayload {
  title: string;
  genre: string;
  premise: string;
  opening_narration: string;
  starting_location: string;
  starting_inventory: string[];
  starting_quests: string[];
  characters: Array<{
    name: string;
    role: string;
    personality: string;
    motivation: string;
    speaking_style: string;
    knowledge_boundary: string;
    initial_trust: number;
    accent_color: string;
  }>;
}

export interface StorySession {
  id: string;
  story_id: string;
  owner_id: string;
  title: string;
  current_state_version: number;
  last_played_at: string;
  created_at: string;
  story_title?: string | null;
  story_genre?: string | null;
}

export interface Message {
  id: string;
  session_id: string;
  turn_id: string | null;
  sequence_num: number;
  role: "user" | "narrator" | "character" | "system";
  character_id: string | null;
  speaker_name: string;
  content: string;
  created_at: string;
}

export interface UsageRecord {
  id: string;
  operation: string;
  provider: string;
  model: string;
  input_tokens: number;
  cached_input_tokens?: number;
  output_tokens: number;
  total_tokens: number;
  is_estimated: boolean;
  ttft_ms: number | null;
  latency_ms: number;
  estimated_cost_usd: number | null;
  context_message_count: number;
  summarized_message_count: number;
  success: boolean;
  error_code: string | null;
  created_at: string;
}

export interface StoryEventItem {
  id: string;
  event_type: string;
  description: string;
  created_at: string;
}

export interface SessionInspectorData {
  session_id: string;
  state_version: number;
  state_data: StoryStateData;
  recent_events: StoryEventItem[];
  total_messages: number;
  recent_context_window: number;
  summarized_message_count: number;
  summary_text: string | null;
  provider: string;
  model: string;
  is_mock_mode: boolean;
  total_input_tokens: number;
  total_cached_input_tokens?: number;
  total_output_tokens: number;
  last_ttft_ms: number | null;
  last_latency_ms: number | null;
  total_estimated_cost_usd: number | null;
  billed_cost_usd?: number | null;
  estimated_only_cost_usd?: number | null;
  has_estimated_usage?: boolean;
  last_suggested_actions?: string[];
  recent_usage: UsageRecord[];
}

export type WSEvent =
  | {
      type: "connected";
      session_id: string;
      state_version: number;
      is_mock_mode: boolean;
    }
  | {
      type: "turn_started";
      turn_id: string;
      client_request_id: string;
      replayed: boolean;
    }
  | {
      type: "speaker_started";
      turn_id: string;
      speaker: string;
      character_id: string | null;
    }
  | {
      type: "token";
      turn_id: string;
      speaker: string;
      text: string;
    }
  | {
      type: "speaker_completed";
      turn_id: string;
      speaker: string;
      content: string;
    }
  | {
      type: "narrative_correction";
      turn_id: string;
      segments: Array<{
        speaker: string;
        character_id: string | null;
        content: string;
      }>;
    }
  | {
      type: "state_updated";
      turn_id: string;
      version: number;
      state: StoryStateData;
    }
  | {
      type: "turn_completed";
      turn_id: string;
      state_version: number;
      suggested_actions: string[];
      replayed: boolean;
    }
  | {
      type: "turn_failed";
      turn_id: string;
      error: string;
      code: string;
    }
  | {
      type: "turn_cancelled";
      turn_id: string;
    }
  | {
      type: "error";
      code: string;
      error: string;
    }
  | { type: "pong" };
