export type StepKind = 'prompt' | 'goto' | 'wait' | 'pause';

export type StepStatus =
  | 'pending'
  | 'running'
  | 'waiting_human'
  | 'success'
  | 'failed'
  | 'skipped'
  | 'stopped';

export interface ScriptItem {
  id: string;
  name: string;
  yaml: string;
  created_at?: number;
  updated_at?: number;
}

export interface StepThought {
  substep: number;
  url?: string;
  goal?: string;
  eval?: string;
  actions?: string[];
}

export interface StepItem {
  index: number;
  kind: StepKind;
  title: string;
  prompt?: string;
  url?: string;
  wait_seconds?: number;
  max_steps: number;
  use_vision?: boolean | null;
  disabled?: boolean;
  status?: StepStatus;
  started_at?: number | null;
  finished_at?: number | null;
  duration?: number | null;
  result?: string;
  error?: string;
  actions_count?: number;
  thoughts?: StepThought[];
  url_after?: string;
}

export interface ParsedScript {
  name: string;
  variables: Record<string, string>;
  default_max_steps: number;
  steps: StepItem[];
}

export interface LogEntry {
  ts: number;
  level: 'info' | 'step' | 'success' | 'warn' | 'error';
  message: string;
  step_index?: number | null;
}

export interface RunnerState {
  status: 'idle' | 'running' | 'paused' | 'waiting_human' | 'stopping';
  run_id: string | null;
  script_name: string;
  current_step: number | null;
  browser_ready: boolean;
  current_url: string;
  waiting_message: string;
  verification_required: boolean;
  steps: StepItem[];
  logs: LogEntry[];
}

export interface LlmConfig {
  engine: string;
  provider: string;
  model_name: string;
  base_url: string;
  api_key: string;
  clear_api_key?: boolean;
  jev_api_key: string;
  clear_jev_api_key?: boolean;
  jev_model: string;
  jev_max_actions: number;
  temperature: number;
  use_vision: boolean;
  default_max_steps?: number;
  tool_calling_method: string;
}

export interface ConfigResponse {
  config: LlmConfig;
  has_api_key: boolean;
  has_jev_api_key: boolean;
  defaults: {
    endpoints: Record<string, string>;
    models: Record<string, string>;
  };
  vnc_password: string;
}

export interface RunRecord {
  run_id: string;
  script_name: string;
  status: string;
  started_at: number;
  finished_at: number;
  duration: number;
  variables: Record<string, string>;
  steps: StepItem[];
}
