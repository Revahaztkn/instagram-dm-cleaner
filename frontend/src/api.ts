export type MessageType = "text" | "photo" | "video" | "post" | "reel" | "voice" | "other" | "unknown";
export const TARGET_TYPES: MessageType[] = ["text", "photo", "video", "post", "reel", "voice", "other"];

export interface ApiErrorBody { code: string; params: Record<string, unknown> }
export interface Conversation {
  id: number; display_name: string; username: string | null; thread_id: string | null; duplicate?: number;
}
export interface Job {
  kind: "connect" | "discover" | "select" | "analysis" | "dry_run" | "unsend";
  status: "running" | "paused" | "stopping" | "finished" | "stopped" | "failed";
  phase: string; conversation_id: number | null; session_id: number | null; total: number; processed: number;
  counts: Record<string, number>; error: ApiErrorBody | null; started_at: string; finished_at: string | null;
}
export interface Session {
  id: number; conversation_id: number; display_name?: string; kind: "analysis" | "dry_run" | "unsend"; status: string;
  target_count: number; succeeded: number; skipped: number; failed: number; history_complete: number | null;
  incomplete_reason: string | null; oldest_label: string | null; error_code: string | null;
  started_at: string; finished_at: string | null;
}
export interface Analysis {
  session: Session; discovered: number; outgoing: number; incoming: number; ambiguous: number; eligible: number;
  unsent: number; skipped: number; failed: number; reasons: Record<string, number>;
  types: Record<MessageType, { outgoing: number; incoming: number; eligible: number; unsent: number }>;
}
export interface AppState {
  demo: boolean; account: string; username: string | null; conversation: Conversation | null; job: Job | null;
  analysis: Analysis | null;
}
export interface MessageRow {
  id: number; position: number; owner: string; type: MessageType; eligible: number; status: string; reason: string | null;
}
export interface LogRow {
  id: number; session_id: number | null; ts: string; level: string; code: string; params: Record<string, unknown>;
}
export interface Settings { language: string; action_delay: number; max_per_run: number; max_failures: number }
export interface Ticket { token: string; count: number; conversation: Conversation; history_complete: boolean }
export type Mark = [owner: string, type: MessageType, eligible: number, status: string];

export class ApiError extends Error {
  body: ApiErrorBody;
  constructor(body: ApiErrorBody) {
    super(body.code);
    this.body = body;
  }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(`/api${path}`, {
    method,
    headers: { "x-idc": "1", ...(body === undefined ? {} : { "content-type": "application/json" }) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new ApiError(data?.error ?? { code: "internal_error", params: { detail: r.status } });
  return data as T;
}
export const get = <T,>(path: string) => call<T>("GET", path);
export const post = <T,>(path: string, body?: unknown) => call<T>("POST", path, body);
export const put = <T,>(path: string, body: unknown) => call<T>("PUT", path, body);

export const isActive = (job: Job | null | undefined): job is Job =>
  !!job && ["running", "paused", "stopping"].includes(job.status);
