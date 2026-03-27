const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

// ---------- Types ----------

export interface Message {
  id?: number;
  role: "user" | "assistant";
  content: string;
  created_at?: string;
}

export interface ChatResponse {
  reply: string;
  tokens_used: number;
  response_time_ms: number;
  audio_base64?: string;
}

export interface Stats {
  total_messages: number;
  total_tokens_used: number;
  total_input_tokens: number;
  total_output_tokens: number;
  estimated_cost_usd: number;
  avg_response_time_ms: number;
  session_started: string;
  elevenlabs_chars_used: number;
}

export interface AgentRun {
  id: number;
  user_id: string;
  request_id: string;
  round_idx: number;
  tool_name: string;
  task: string;
  result: string;
  status: string;
  duration_ms: number;
  created_at: string;
}

export interface Job {
  id: number;
  user_id: string;
  kind: string;
  payload: Record<string, unknown>;
  status: string;
  result_text: string;
  created_at: string;
  updated_at: string;
}

export interface Ticket {
  id: number;
  user_id: string;
  request_id: string;
  status: string;
  summary: string;
  created_at: string;
}

export interface AgentEvent {
  timestamp: number;
  request_id: string;
  event_type: string;
  agent_name: string;
  tool_name: string;
  detail: string;
  round_idx: number;
  duration_ms: number;
  status: string;
  parent_agent: string;
}

export interface CostToday {
  daily_total: { cost_usd: number; call_count: number };
  global_cap_usd: number;
  by_agent: Array<{
    agent: string;
    cost_usd: number;
    call_count: number;
    cap_usd: number;
  }>;
}

export interface PolicyDecision {
  id: number;
  tool_name: string;
  action_class: string;
  decision: string;
  reason: string;
  ticket_id: number | null;
  created_at: string;
}

export interface Schedule {
  id: number;
  user_id: string;
  name: string;
  cron_expr: string;
  kind: string;
  payload: Record<string, unknown>;
  enabled: boolean;
  created_at: string;
}

export interface AgentCard {
  id: number;
  user_id: string;
  pillar: string;
  agent: string;
  title: string;
  content: string;
  pinned: boolean;
  created_at: string;
}

// ---------- Headers ----------

const WEB_HEADERS = {
  "Content-Type": "application/json",
  "x-agency-client": "web",
};

const JSON_HEADERS = {
  "Content-Type": "application/json",
};

// ---------- API Functions ----------

export async function sendChat(
  message: string,
  userId: string
): Promise<ChatResponse> {
  const res = await fetch(`${API_BASE}/chat`, {
    method: "POST",
    headers: JSON_HEADERS,
    body: JSON.stringify({ message, user_id: userId }),
  });
  if (!res.ok) throw new Error(`Chat failed: ${res.status}`);
  return res.json();
}

export async function streamChat(
  message: string,
  userId: string,
  onEvent: (event: Record<string, unknown>) => void
): Promise<void> {
  const res = await fetch(`${API_BASE}/chat/stream`, {
    method: "POST",
    headers: JSON_HEADERS,
    body: JSON.stringify({ message, user_id: userId }),
  });
  if (!res.ok) throw new Error(`Stream failed: ${res.status}`);
  const reader = res.body?.getReader();
  if (!reader) return;
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() || "";
    for (const line of lines) {
      if (line.startsWith("data: ")) {
        try {
          onEvent(JSON.parse(line.slice(6)));
        } catch {}
      }
    }
  }
}

export async function getHistory(userId: string): Promise<Message[]> {
  const res = await fetch(`${API_BASE}/history/${userId}`);
  if (!res.ok) return [];
  return res.json();
}

export async function getStats(): Promise<Stats> {
  const res = await fetch(`${API_BASE}/stats`);
  return res.json();
}

export async function getAgentRuns(
  userId: string,
  limit = 100
): Promise<AgentRun[]> {
  const res = await fetch(`${API_BASE}/agent-runs/${userId}?limit=${limit}`, {
    headers: WEB_HEADERS,
  });
  if (!res.ok) return [];
  return res.json();
}

export async function getJobs(
  userId: string,
  limit = 100,
  status?: string
): Promise<Job[]> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (status) params.set("status", status);
  const res = await fetch(`${API_BASE}/jobs/${userId}?${params}`, {
    headers: WEB_HEADERS,
  });
  if (!res.ok) return [];
  return res.json();
}

export async function approveJob(
  userId: string,
  jobId: number,
  approved: boolean
): Promise<void> {
  await fetch(`${API_BASE}/jobs/${userId}/${jobId}/approve`, {
    method: "PATCH",
    headers: WEB_HEADERS,
    body: JSON.stringify({ approved }),
  });
}

export async function getTickets(
  userId: string,
  limit = 100
): Promise<Ticket[]> {
  const res = await fetch(`${API_BASE}/tickets/${userId}?limit=${limit}`, {
    headers: WEB_HEADERS,
  });
  if (!res.ok) return [];
  return res.json();
}

export async function getCostToday(): Promise<CostToday> {
  const res = await fetch(`${API_BASE}/cost/today`, {
    headers: WEB_HEADERS,
  });
  return res.json();
}

export async function getPolicyLog(limit = 200): Promise<PolicyDecision[]> {
  const res = await fetch(`${API_BASE}/policy-log?limit=${limit}`, {
    headers: WEB_HEADERS,
  });
  if (!res.ok) return [];
  return res.json();
}

export async function getSchedules(userId: string): Promise<Schedule[]> {
  const res = await fetch(`${API_BASE}/schedules/${userId}`, {
    headers: WEB_HEADERS,
  });
  if (!res.ok) return [];
  return res.json();
}

export async function getRecentEvents(limit = 50): Promise<AgentEvent[]> {
  const res = await fetch(`${API_BASE}/agent-events/recent?limit=${limit}`);
  if (!res.ok) return [];
  return res.json();
}

export async function getPillars(userId: string): Promise<string[]> {
  const res = await fetch(`${API_BASE}/pillars/${userId}`, {
    headers: WEB_HEADERS,
  });
  if (!res.ok) return [];
  return res.json();
}

export async function getPillarCards(
  userId: string,
  pillar: string,
  limit = 50
): Promise<AgentCard[]> {
  const res = await fetch(
    `${API_BASE}/pillar-cards/${userId}/${pillar}?limit=${limit}`,
    { headers: WEB_HEADERS }
  );
  if (!res.ok) return [];
  return res.json();
}

export function subscribeAgentEvents(
  onEvent: (event: AgentEvent) => void
): EventSource {
  const es = new EventSource(`${API_BASE}/agent-events/stream`);
  es.onmessage = (e) => {
    try {
      onEvent(JSON.parse(e.data));
    } catch {}
  };
  return es;
}
