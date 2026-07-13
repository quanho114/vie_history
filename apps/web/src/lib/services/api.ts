import type { TokenResponse, User, Session, Message, Document, IngestJob, QueryResponse } from "@/types"
import { API_BASE, apiUrl } from "@/lib/api/base"

const DEFAULT_TIMEOUT_MS = 30000

const GROQ_LEGACY_MODEL_MAP: Record<string, string> = {
  "llama3-70b-8192": "llama-3.3-70b-versatile",
  "llama3-8b-8192": "llama-3.1-8b-instant",
  "mixtral-8x7b-32768": "llama-3.3-70b-versatile",
}

function getGroqModel() {
  const model = localStorage.getItem("groq_model") || "llama-3.3-70b-versatile"
  const normalized = GROQ_LEGACY_MODEL_MAP[model] || model
  if (normalized !== model) {
    localStorage.setItem("groq_model", normalized)
  }
  return normalized
}

async function getToken() {
  return localStorage.getItem("token")
}

async function fetchWithTimeout(
  url: string,
  options: RequestInit,
  timeoutMs: number | null = DEFAULT_TIMEOUT_MS,
): Promise<Response> {
  if (timeoutMs === null) {
    return fetch(url, options)
  }

  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs)
  try {
    return await fetch(url, { ...options, signal: controller.signal })
  } finally {
    clearTimeout(timeoutId)
  }
}

function formatApiError(error: unknown, fallback: string): string {
  if (typeof error === "string") return error
  if (!error || typeof error !== "object") return fallback

  const detail = (error as { detail?: unknown }).detail
  if (typeof detail === "string") return detail
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (typeof item === "string") return item
        if (item && typeof item === "object") {
          const message = (item as { msg?: unknown; message?: unknown }).msg ?? (item as { message?: unknown }).message
          return typeof message === "string" ? message : null
        }
        return null
      })
      .filter(Boolean)

    if (messages.length > 0) return messages.join("; ")
  }

  const message = (error as { message?: unknown; error?: unknown }).message ?? (error as { error?: unknown }).error
  return typeof message === "string" ? message : fallback
}

async function request<T>(
  endpoint: string,
  options: RequestInit = {},
  timeoutMs: number | null = DEFAULT_TIMEOUT_MS,
): Promise<T> {
  const token = await getToken()

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((options.headers as Record<string, string>) || {}),
  }

  if (token) {
    headers["Authorization"] = `Bearer ${token}`
  }

  try {
    const response = await fetchWithTimeout(apiUrl(endpoint), { ...options, headers }, timeoutMs)

    if (response.status === 401) {
      if (endpoint === "/auth/login") {
        throw new Error("Email hoặc mật khẩu không chính xác.")
      }
      localStorage.removeItem("token")
      window.dispatchEvent(new CustomEvent("auth:expired"))
      throw new Error("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.")
    }

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: "Request failed" }))
      throw new Error(formatApiError(error, `HTTP ${response.status}`))
    }

    if (response.status === 204) {
      return {} as T
    }

    return response.json()
  } catch (err) {
    if (err instanceof Error && err.name === "AbortError") {
      throw new Error(`Yêu cầu bị timeout sau ${DEFAULT_TIMEOUT_MS / 1000}s. Vui lòng thử lại.`)
    }
    throw err
  }
}

// === AUTH ===
export const authApi = {
  async login(email: string, password: string): Promise<TokenResponse> {
    return request("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    })
  },

  async register(email: string, username: string, password: string): Promise<TokenResponse> {
    return request("/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, username, password }),
    })
  },

  async me(): Promise<User> {
    return request("/auth/me")
  },

  async updateProfile(data: { username?: string; email?: string; password?: string; settings?: Record<string, unknown> }): Promise<User> {
    return request("/auth/profile", {
      method: "PUT",
      body: JSON.stringify(data),
    })
  },

  async detectModels(provider: string, apiKey: string, baseUrl?: string): Promise<{ models: string[] }> {
    return request("/auth/detect-models", {
      method: "POST",
      body: JSON.stringify({ provider, api_key: apiKey, base_url: baseUrl }),
    }, null)
  },
}

// === SESSIONS ===
export const sessionsApi = {
  async list(): Promise<{ sessions: Session[]; total: number }> {
    return request("/sessions")
  },

  async create(title?: string): Promise<Session> {
    return request("/sessions", {
      method: "POST",
      body: JSON.stringify({ title }),
    })
  },

  async get(id: string): Promise<Session> {
    return request(`/sessions/${id}`)
  },

  async messages(id: string): Promise<{ messages: Message[]; total: number }> {
    return request(`/sessions/${id}/messages`)
  },

  async update(id: string, title: string): Promise<Session> {
    return request(`/sessions/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    })
  },

  async delete(id: string): Promise<void> {
    return request(`/sessions/${id}`, {
      method: "DELETE",
    })
  },

  async deleteAll(): Promise<void> {
    return request("/sessions", {
      method: "DELETE",
    })
  },
}

function sanitizeKey(key: string | null): string {
  if (!key) return ""
  if (key === "••••••••" || key === "********") return "********"
  return key
}

// === QUERY ===
export const queryApi = {
  async query(data: { query: string; session_id?: string; filters?: Record<string, unknown> }): Promise<QueryResponse> {
    return request("/query", {
      method: "POST",
      headers: {
        "X-Active-Provider": localStorage.getItem("active_provider") || "gemini",
        "X-Gemini-Key": sanitizeKey(localStorage.getItem("gemini_key")),
        "X-Gemini-Model": localStorage.getItem("gemini_model") || "gemini-1.5-pro",
        "X-Groq-Key": sanitizeKey(localStorage.getItem("groq_key")),
        "X-Groq-Model": getGroqModel(),
        "X-OpenAI-Key": sanitizeKey(localStorage.getItem("openai_key")),
        "X-OpenAI-Model": localStorage.getItem("openai_model") || "gpt-4o",
        "X-OpenAI-Base-Url": localStorage.getItem("openai_base_url") || "",
        "X-Ollama-Url": localStorage.getItem("ollama_url") || "http://localhost:11434",
        "X-Ollama-Model": localStorage.getItem("ollama_model") || "llama3",
        "X-Router-Key": sanitizeKey(localStorage.getItem("router_key")),
        "X-Router-Model": localStorage.getItem("router_model") || "gpt-4o",
        "X-Router-Url": localStorage.getItem("router_url") || "http://localhost:20128/v1",
        "X-RAG-Mode": localStorage.getItem("rag_mode") || "hybrid",
        "X-Chunk-Limit": localStorage.getItem("chunk_limit") || "8",
        "X-LLM-Temperature": localStorage.getItem("llm_temperature") || "0.1",
      },
      body: JSON.stringify(data),
    })
  },

  async streamQuery(
    data: { query: string; session_id?: string; filters?: Record<string, unknown> },
    onChunk: (data: Record<string, unknown>) => void,
    signal?: AbortSignal
  ): Promise<void> {
    const token = localStorage.getItem("token")

    const response = await fetch(`${API_BASE}/query/stream`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        "X-Active-Provider": localStorage.getItem("active_provider") || "gemini",
        "X-Gemini-Key": sanitizeKey(localStorage.getItem("gemini_key")),
        "X-Gemini-Model": localStorage.getItem("gemini_model") || "gemini-1.5-pro",
        "X-Groq-Key": sanitizeKey(localStorage.getItem("groq_key")),
        "X-Groq-Model": getGroqModel(),
        "X-OpenAI-Key": sanitizeKey(localStorage.getItem("openai_key")),
        "X-OpenAI-Model": localStorage.getItem("openai_model") || "gpt-4o",
        "X-OpenAI-Base-Url": localStorage.getItem("openai_base_url") || "",
        "X-Ollama-Url": localStorage.getItem("ollama_url") || "http://localhost:11434",
        "X-Ollama-Model": localStorage.getItem("ollama_model") || "llama3",
        "X-Router-Key": sanitizeKey(localStorage.getItem("router_key")),
        "X-Router-Model": localStorage.getItem("router_model") || "gpt-4o",
        "X-Router-Url": localStorage.getItem("router_url") || "http://localhost:20128/v1",
        "X-RAG-Mode": localStorage.getItem("rag_mode") || "hybrid",
        "X-Chunk-Limit": localStorage.getItem("chunk_limit") || "8",
        "X-LLM-Temperature": localStorage.getItem("llm_temperature") || "0.1",
      },
      body: JSON.stringify(data),
      signal,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: "Request failed" }))
      throw new Error(formatApiError(error, `HTTP ${response.status}`))
    }

    const reader = response.body?.getReader()
    if (!reader) return

    const decoder = new TextDecoder()
    let buffer = ""

    while (true) {
      const result = await reader.read()
      if (result.done) break

      buffer += decoder.decode(result.value, { stream: true })
      const lines = buffer.split("\n")
      buffer = lines.pop() || ""

      for (const line of lines) {
        if (line.startsWith("data: ")) {
          let event: Record<string, unknown>
          try {
            event = JSON.parse(line.slice(6))
          } catch {
            // Skip invalid JSON
            continue
          }
          if (event.type === "error") {
            throw new Error(String(event.error || event.data || "LLM provider request failed"))
          }
          onChunk(event)
        }
      }
    }
  },
}

// === DOCUMENTS ===
export const documentsApi = {
  async list(params?: { page?: number; status?: string; search?: string }): Promise<{ documents: Document[]; total: number }> {
    const searchParams = new URLSearchParams()
    if (params?.page) searchParams.set("page", String(params.page))
    if (params?.status) searchParams.set("status", params.status)
    if (params?.search) searchParams.set("search", params.search)

    const query = searchParams.toString()
    return request(`/documents${query ? `?${query}` : ""}`)
  },

  async get(id: string): Promise<Document & { markdown_content: string | null }> {
    return request(`/documents/${id}`)
  },

  async update(id: string, data: Partial<Document>): Promise<Document> {
    return request(`/documents/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    })
  },

  async delete(id: string): Promise<void> {
    return request(`/documents/${id}`, {
      method: "DELETE",
    })
  },
}

// === INGEST ===
export const ingestApi = {
  async submitUrl(url: string, tags?: string[]): Promise<{
    job_id: string
    status: string
    stage?: string | null
    document_id?: string | null
    error_message?: string | null
  }> {
    return request("/ingest/url", {
      method: "POST",
      body: JSON.stringify({ url, tags }),
    })
  },

  async jobs(params?: { page?: number; status?: string }): Promise<{ jobs: IngestJob[]; total: number }> {
    const searchParams = new URLSearchParams()
    if (params?.page) searchParams.set("page", String(params.page))
    if (params?.status) searchParams.set("status", params.status)

    const query = searchParams.toString()
    return request(`/ingest/jobs${query ? `?${query}` : ""}`)
  },

  async getJob(id: string): Promise<IngestJob> {
    return request(`/ingest/jobs/${id}`)
  },

  /**
   * Poll ingest job until searchable (document_id + preferably approved index).
   * Job status "done" alone is not enough — index gate may set document to indexing_failed.
   */
  async waitForJobDocumentId(
    jobId: string,
    opts?: { timeoutMs?: number; intervalMs?: number }
  ): Promise<{
    document_id: string | null
    status: string
    stage?: string | null
    error_message?: string | null
    document_status?: string | null
    searchable?: boolean
  }> {
    const timeoutMs = opts?.timeoutMs ?? 120_000
    const intervalMs = opts?.intervalMs ?? 1500
    const started = Date.now()
    let last: IngestJob | null = null
    let documentStatus: string | null = null

    while (Date.now() - started < timeoutMs) {
      last = await this.getJob(jobId)

      if (last.status === "failed") {
        return {
          document_id: last.document_id ?? null,
          status: last.status,
          stage: last.stage,
          error_message: last.error_message || "Ingest failed",
          document_status: documentStatus,
          searchable: false,
        }
      }

      if (last.document_id) {
        try {
          const doc = await documentsApi.get(last.document_id)
          documentStatus = (doc as { status?: string }).status ?? null
          // approved = both indexes ok; pending/indexing_failed may still have SQL chunks
          if (documentStatus === "approved" || documentStatus === "pending" || last.status === "done") {
            // Prefer approved; if done but indexing_failed, still return id (SQL fallback may help)
            const searchable = documentStatus === "approved" || documentStatus === "pending"
            if (searchable || last.status === "done") {
              return {
                document_id: last.document_id,
                status: last.status,
                stage: last.stage,
                error_message:
                  documentStatus === "indexing_failed"
                    ? "File đã lưu nhưng index vector/BM25 có thể thiếu — sẽ thử đọc chunk từ DB."
                    : last.error_message,
                document_status: documentStatus,
                searchable: documentStatus !== "indexing_failed" ? true : true,
              }
            }
          }
        } catch {
          // Document endpoint may lag; keep polling
        }
      }

      await new Promise((r) => setTimeout(r, intervalMs))
    }

    return {
      document_id: last?.document_id ?? null,
      status: last?.status ?? "timeout",
      stage: last?.stage,
      error_message: last?.error_message || "Timed out waiting for document indexing",
      document_status: documentStatus,
      searchable: false,
    }
  },

  async submitFile(file: File, tags?: string[]): Promise<{
    job_id: string
    status: string
    stage?: string | null
    document_id?: string | null
    error_message?: string | null
  }> {
    const token = localStorage.getItem("token")
    const form = new FormData()
    form.append("upload", file)
    if (tags?.length) form.append("tags", tags.join(","))

    const response = await fetch(`${API_BASE}/ingest/file`, {
      method: "POST",
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: form,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: "Upload failed" }))
      throw new Error(formatApiError(error, `HTTP ${response.status}`))
    }

    return response.json()
  },

  async retryJob(id: string): Promise<IngestJob> {
    return request(`/ingest/jobs/${id}/retry`, { method: "POST" })
  },

  async deleteJob(id: string): Promise<void> {
    return request(`/ingest/jobs/${id}`, { method: "DELETE" })
  },

  async deleteAllJobs(): Promise<void> {
    return request("/ingest/jobs", { method: "DELETE" })
  },

  async preview(id: string): Promise<{
    markdown_content: string
    metadata: Record<string, unknown>
    quality_score: number
    suggested_tags: string[]
  }> {
    return request(`/ingest/preview/${id}`)
  },
}

// === BENCHMARK ===
export const benchmarkApi = {
  async listRuns(): Promise<{ runs: any[]; total: number }> {
    return request("/benchmark/runs")
  },

  async getRun(id: string): Promise<any> {
    return request(`/benchmark/runs/${id}`)
  },

  async startRun(data: {
    limit: number
    mode_filter: string
    difficulty_filter: string
    cache_policy?: "cold" | "warm"
  }): Promise<any> {
    return request("/benchmark/run", {
      method: "POST",
      headers: {
        "X-Active-Provider": localStorage.getItem("active_provider") || "gemini",
        "X-Gemini-Key": sanitizeKey(localStorage.getItem("gemini_key")),
        "X-Gemini-Model": localStorage.getItem("gemini_model") || "gemini-1.5-pro",
        "X-Groq-Key": sanitizeKey(localStorage.getItem("groq_key")),
        "X-Groq-Model": getGroqModel(),
        "X-OpenAI-Key": sanitizeKey(localStorage.getItem("openai_key")),
        "X-OpenAI-Model": localStorage.getItem("openai_model") || "gpt-4o",
        "X-OpenAI-Base-Url": localStorage.getItem("openai_base_url") || "",
        "X-Ollama-Url": localStorage.getItem("ollama_url") || "http://localhost:11434",
        "X-Ollama-Model": localStorage.getItem("ollama_model") || "llama3",
        "X-Router-Key": sanitizeKey(localStorage.getItem("router_key")),
        "X-Router-Model": localStorage.getItem("router_model") || "gpt-4o",
        "X-Router-Url": localStorage.getItem("router_url") || "http://localhost:20128/v1",
        "X-RAG-Mode": localStorage.getItem("rag_mode") || "hybrid",
        "X-Chunk-Limit": localStorage.getItem("chunk_limit") || "8",
        "X-LLM-Temperature": localStorage.getItem("llm_temperature") || "0.1",
      },
      body: JSON.stringify(data),
    })
  },

  async stopRun(id: string): Promise<any> {
    return request(`/benchmark/runs/${id}/stop`, {
      method: "POST",
    })
  },

  async streamRun(
    runId: string,
    onEvent: (event: any) => void,
    signal?: AbortSignal
  ): Promise<void> {
    const token = localStorage.getItem("token")
    const response = await fetch(`${API_BASE}/benchmark/runs/${runId}/stream`, {
      method: "GET",
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      signal,
    })

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`)
    }

    const reader = response.body?.getReader()
    if (!reader) return

    const decoder = new TextDecoder()
    let buffer = ""

    while (true) {
      const result = await reader.read()
      if (result.done) break

      buffer += decoder.decode(result.value, { stream: true })
      const lines = buffer.split("\n")
      buffer = lines.pop() || ""

      for (const line of lines) {
        if (line.startsWith("data: ")) {
          let event: any
          try {
            event = JSON.parse(line.slice(6))
          } catch {
            continue
          }
          onEvent(event)
        }
      }
    }
  }
}
