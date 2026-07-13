import { useState, useEffect, useRef } from "react"
import { cn } from "@/lib/utils/cn"
import {
  Compass,
  Search,
  Calendar,
  GitCommit,
  Brain,
  AlertTriangle,
  CheckCircle,
  Database,
  BookOpen,
  ChevronDown,
  Loader2,
  Sparkles,
} from "lucide-react"
import { humanizeTraceItem } from "@/lib/utils/traceLabels"

export interface AgentTraceItem {
  agent?: string
  action?: string
  status?: "success" | "failed" | "pending" | string
  /** V2 structured events (route/retrieve/grade/compose/verify/gate/…) */
  event?: string
  details?: unknown
}

/** Normalize backend rows into user-facing Vietnamese labels (never raw JSON). */
function normalizeTraceItem(raw: AgentTraceItem | Record<string, unknown> | null | undefined): AgentTraceItem {
  return humanizeTraceItem(raw)
}

interface LiveThinkingPanelProps {
  liveTrace: AgentTraceItem[] | null
  isStreaming: boolean
  finalTrace: {
    agent_trace?: AgentTraceItem[]
    total_ms?: number
    workflow?: string
    verification_result?: {
      total_claims?: number
      supported_claims?: number
      partial_claims?: number
      unsupported_claims?: string[]
      claim_support_rate?: number
      needs_rewrite?: boolean
    }
    final_quality_gate?: {
      pass?: boolean
      reason?: string
      claim_support_rate?: number
      unsupported_claims?: string[]
    }
  } | null
}

// ── Agent Icon Selector ──────────────────────────────────────
function getAgentIcon(agentName: string | undefined | null, isActive: boolean = false) {
  const name = String(agentName ?? "system").toLowerCase()
  const cls = isActive ? "w-3 h-3 stroke-[2.5]" : "w-3 h-3 stroke-[1.8]"
  
  if (
    name.includes("supervisor") ||
    name.includes("planner") ||
    name.includes("greeting") ||
    name.includes("gateway") ||
    name.includes("route") ||
    name.includes("orchestrator") ||
    name.includes("fast") ||
    name.includes("graph mode") ||
    name.includes("agentic")
  )
    return <Compass className={cn(cls, "text-[#cc785c]", isActive && "drop-shadow-[0_0_3px_rgba(204,120,92,0.45)]")} />
  if (
    name.includes("retrieval") ||
    name.includes("retrieve") ||
    name.includes("tools") ||
    name.includes("research")
  )
    return <Search className={cn(cls, "text-blue-500", isActive && "drop-shadow-[0_0_3px_rgba(59,130,246,0.45)]")} />
  if (name.includes("grade") || name.includes("evidence"))
    return <CheckCircle className={cn(cls, "text-emerald-500", isActive && "drop-shadow-[0_0_3px_rgba(16,185,129,0.45)]")} />
  if (name.includes("timeline"))
    return <Calendar className={cn(cls, "text-teal-500", isActive && "drop-shadow-[0_0_3px_rgba(20,184,166,0.45)]")} />
  if (name.includes("graph"))
    return <GitCommit className={cn(cls, "text-indigo-500", isActive && "drop-shadow-[0_0_3px_rgba(99,102,241,0.45)]")} />
  if (name.includes("world"))
    return <Sparkles className={cn(cls, "text-violet-500", isActive && "drop-shadow-[0_0_3px_rgba(168,85,247,0.45)]")} />
  if (
    name.includes("reasoning") ||
    name.includes("synthesizer") ||
    name.includes("compose")
  )
    return <Brain className={cn(cls, "text-rose-500", isActive && "drop-shadow-[0_0_3px_rgba(244,63,94,0.45)]")} />
  if (
    name.includes("critic") ||
    name.includes("verify") ||
    name.includes("verifier") ||
    name.includes("gate") ||
    name.includes("repair") ||
    name.includes("reflection") ||
    name.includes("early stop")
  )
    return <AlertTriangle className={cn(cls, "text-amber-500", isActive && "drop-shadow-[0_0_3px_rgba(245,158,11,0.45)]")} />
  if (name.includes("memory") || name.includes("consolidation"))
    return <Database className={cn(cls, "text-cyan-500", isActive && "drop-shadow-[0_0_3px_rgba(6,182,212,0.45)]")} />
  return <BookOpen className={cn(cls, "text-stone-500")} />
}

// ── Elapsed Timer ────────────────────────────────────────────
function ElapsedTimer({ stopped }: { stopped?: boolean }) {
  const [elapsed, setElapsed] = useState(0)
  const startRef = useRef(Date.now())

  useEffect(() => {
    if (stopped) return
    const interval = setInterval(() => {
      setElapsed(Date.now() - startRef.current)
    }, 100)
    return () => clearInterval(interval)
  }, [stopped])

  return (
    <span className="tabular-nums font-mono text-[11px]" style={{ color: "var(--muted)" }}>
      {(elapsed / 1000).toFixed(1)}s
    </span>
  )
}

// ── Single Thinking Step ─────────────────────────────────────
function ThinkingStep({ step, isActive }: { step: AgentTraceItem; isActive: boolean }) {
  const normalized = normalizeTraceItem(step)
  const isFailed = normalized.status === "failed"
  const isPending = normalized.status === "pending"

  return (
    <div className={cn("relative flex items-start gap-2.5 text-[11px] pl-3.5 transition-all duration-200")}>
      {/* Timeline Dot Indicator */}
      <div
        className={cn(
          "absolute left-0 top-[7px] w-2 h-2 rounded-full -translate-x-1/2 border transition-all duration-300 z-10",
          isFailed ? "bg-red-500 border-red-300 ring-2 ring-red-100/50" :
          isPending ? "bg-amber-400 border-amber-200 ring-2 ring-amber-100/50 animate-pulse" :
          isActive ? "bg-[#cc785c] border-white dark:border-stone-950 ring-4 ring-[#cc785c]/25 animate-pulse shadow-[0_0_8px_rgba(204,120,92,0.5)]" :
          "bg-stone-300 dark:bg-stone-700 border-stone-200 dark:border-stone-800"
        )}
      />
      
      <div className={cn(
        "flex-1 min-w-0 space-y-0.5 py-0.5 px-2 rounded-lg transition-all duration-200",
        isActive ? "bg-[#cc785c]/8 dark:bg-[#cc785c]/8 border border-[#cc785c]/15 shadow-sm" : "border border-transparent"
      )}>
        <div className="flex items-center gap-1.5">
          <div className="flex-shrink-0">
            {getAgentIcon(normalized.agent, isActive)}
          </div>
          <span className={cn("font-bold text-[11.5px] transition-colors", isActive ? "text-[#cc785c]" : "text-stone-700 dark:text-stone-300")}>
            {normalized.agent}
          </span>
          {isFailed && (
            <span className="text-[8px] px-1 py-0.2 rounded-full bg-red-50 text-red-600 border border-red-100 font-medium">
              Cần tìm kiếm lại
            </span>
          )}
        </div>
        <p className="leading-relaxed text-[11px] text-stone-600 dark:text-stone-400">
          {normalized.action}
        </p>
      </div>
    </div>
  )
}

// ── Typing dots (shown when streaming but no steps yet) ───────
function TypingDots() {
  return (
    <div className="flex items-center gap-2 px-3.5 py-2">
      <div className="flex gap-1">
        {[0, 0.15, 0.3].map((delay, i) => (
          <span
            key={i}
            className="w-1.5 h-1.5 rounded-full bg-[#cc785c]"
            style={{ animation: `pulse 1s ease-in-out infinite`, animationDelay: `${delay}s` }}
          />
        ))}
      </div>
      <span className="text-[11px] italic" style={{ color: "var(--muted)" }}>
        Đang phân loại câu hỏi...
      </span>
    </div>
  )
}

// ── Main Component ───────────────────────────────────────────
export function LiveThinkingPanel({ liveTrace, isStreaming, finalTrace }: LiveThinkingPanelProps) {
  const panelRef = useRef<HTMLDivElement>(null)

  // What to render
  // IMPORTANT: while streaming, always prefer liveTrace (updated per-node via SSE).
  // Only switch to finalTrace after streaming is fully done.
  const isLive = isStreaming  // panel is "live" for the entire duration of the stream
  const rawTraceItems = isStreaming
    ? (liveTrace || [])                                   // live: incremental per-node updates
    : (finalTrace?.agent_trace || liveTrace || [])        // done: use final trace from message
  const traceItems = rawTraceItems.map((s) => normalizeTraceItem(s))
  const totalMs = finalTrace?.total_ms || 0
  const hasSteps = traceItems.length > 0
  const verification = finalTrace?.verification_result
  const finalGate = finalTrace?.final_quality_gate

  const hasFailed = traceItems.some(step => step.status === "failed")
  const hasFinalGate = Boolean(finalGate)
  const isSafeFallback = hasFinalGate && finalGate?.pass === false
  const hasHardFailure = hasFailed && !hasFinalGate

  // Expanded state: always open while streaming, collapsible after done
  const [isExpanded, setIsExpanded] = useState(true)

  // Keep expanded while streaming; auto-collapse 500ms after streaming ends
  useEffect(() => {
    if (isStreaming) {
      setIsExpanded(true)
      return
    }
    if (!isStreaming && hasSteps) {
      const timer = setTimeout(() => setIsExpanded(false), 500)
      return () => clearTimeout(timer)
    }
  }, [isStreaming, hasSteps])

  // Auto-scroll to latest step while live
  useEffect(() => {
    if (panelRef.current && isLive) {
      panelRef.current.scrollTop = panelRef.current.scrollHeight
    }
  }, [traceItems.length, isLive])

  // Show panel whenever streaming (even before first trace item)
  const shouldRender = isStreaming || hasSteps
  if (!shouldRender) return null

  return (
    <div
      className={cn(
        "mb-4 rounded-2xl overflow-hidden transition-all duration-300 ease-in-out",
        isLive
          ? "border border-[#cc785c]/15 bg-white/65 dark:bg-[#1c1a16]/65 backdrop-blur-md shadow-[0_4px_24px_-4px_rgba(204,120,92,0.06)]"
          : isExpanded
            ? "border border-stone-200/50 dark:border-stone-800/50 bg-stone-50/40 dark:bg-stone-900/40 backdrop-blur-sm shadow-[0_4px_20px_-8px_rgba(0,0,0,0.02)]"
            : "border-none bg-transparent"
      )}
    >
      {/* ── Header ─────────────────────────────────────── */}
      {!isLive ? (
        <div className="py-1">
          <button
            type="button"
            onClick={() => setIsExpanded(!isExpanded)}
            className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl text-[11.5px] font-semibold transition-all duration-200 hover:bg-stone-100/80 dark:hover:bg-stone-800/80 text-stone-500 dark:text-stone-400 border border-transparent hover:border-stone-200/50 dark:hover:border-[#cc785c]/10 bg-stone-50/50 dark:bg-stone-900/50 shadow-sm"
            style={{ cursor: "pointer" }}
          >
            <span className="font-medium">
              {isExpanded ? "Ẩn quá trình phân tích" : "Xem quá trình phân tích"}
            </span>
            {totalMs > 0 && (
              <span className="opacity-80 font-mono text-[10.5px] bg-stone-200/50 dark:bg-stone-800/50 px-1.5 py-0.5 rounded-md">
                {(totalMs / 1000).toFixed(1)}s • {traceItems.length} bước
              </span>
            )}
            <ChevronDown
              className={cn("w-3.5 h-3.5 transition-transform duration-200 ml-0.5", isExpanded && "rotate-180")}
              style={{ color: "var(--muted)" }}
            />
          </button>
        </div>
      ) : (
        <button
          className="w-full px-4 py-3 flex items-center justify-between text-left border-none bg-transparent"
          style={{ cursor: "default" }}
        >
          <div className="flex items-center gap-2.5">
            <div className="w-5 h-5 rounded-full bg-[#cc785c]/10 flex items-center justify-center relative flex-shrink-0">
              <span className="w-2 h-2 rounded-full bg-[#cc785c] animate-ping absolute" />
              <span className="w-1.5 h-1.5 rounded-full bg-[#cc785c] relative" />
            </div>

            <div className="flex items-center gap-1.5 flex-wrap">
              <span
                className="font-semibold text-[12px] tracking-wide text-[#cc785c]"
              >
                Đang nghiên cứu nguồn...
              </span>
              <span className="text-[11px] text-stone-400">•</span>
              <ElapsedTimer />
              {hasSteps && (
                <>
                  <span className="text-[11px] text-stone-400">•</span>
                  <span className="text-[11px] font-medium text-stone-500 dark:text-stone-400">
                    {traceItems.length} bước
                  </span>
                </>
              )}
            </div>
          </div>
        </button>
      )}

      {/* ── Body — always visible while live ───────────── */}
      <div
        ref={panelRef}
        className={cn(
          "overflow-hidden transition-all duration-300 ease-in-out",
          isLive
            ? "max-h-[500px] overflow-y-auto opacity-100"   // always open while streaming
            : isExpanded
              ? "max-h-[400px] overflow-y-auto opacity-100"  // manually expanded after done
              : "max-h-0 opacity-0"                          // collapsed
        )}
      >
        <div className="px-4 pb-3.5">
          <div className="h-px w-full mb-3.5 bg-stone-200/50 dark:bg-stone-800/50" />

          {/* No steps yet: show typing indicator */}
          {!hasSteps && isLive && <TypingDots />}

          {/* Steps list with visual timeline vertical line */}
          {hasSteps && (
            <div className="relative ml-2 pl-3 border-l border-stone-300/80 dark:border-stone-700/80 space-y-2 py-1">
              {traceItems.map((step, idx) => (
                <ThinkingStep
                  key={idx}
                  step={step}
                  isActive={isLive && idx === traceItems.length - 1}
                />
              ))}
            </div>
          )}

          {!isLive && (verification || finalGate) && (
            <div
              className="mt-4 rounded-xl border border-stone-200/60 dark:border-stone-800/60 p-3 bg-white/40 dark:bg-[#1a1815]/30 backdrop-blur-sm shadow-sm"
            >
              <div className="flex items-center gap-2">
                {finalGate?.pass ? (
                  <CheckCircle className="w-3.5 h-3.5 text-emerald-500 flex-shrink-0" />
                ) : (
                  <AlertTriangle className="w-3.5 h-3.5 text-amber-500 flex-shrink-0" />
                )}
                <span className="font-semibold text-[12px]" style={{ color: "var(--ink)" }}>
                  {finalGate?.pass ? "Đã đối chiếu chéo tài liệu gốc" : "Kết quả đối chiếu chéo (cần lưu ý)"}
                </span>
              </div>

              {verification && (verification.total_claims ?? 0) > 0 && (
                <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] font-medium text-stone-500 dark:text-stone-400">
                  <span className="bg-stone-100 dark:bg-stone-800 px-1.5 py-0.5 rounded">
                    Mức hỗ trợ:{" "}
                    {Math.round(
                      (verification.claim_support_rate ?? finalGate?.claim_support_rate ?? 0) * 100
                    )}
                    %
                  </span>
                  <span>Khớp nguồn: {verification.supported_claims ?? 0}</span>
                  {(verification.unsupported_claims?.length ?? 0) > 0 && (
                    <span className="text-amber-600 dark:text-amber-500">Cần chỉnh thêm: {verification.unsupported_claims?.length}</span>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Live: "processing next step" indicator */}
          {isLive && hasSteps && (
            <div className="flex items-center gap-2 mt-3.5 pl-5">
              <div className="flex gap-1">
                {[0, "0.2s", "0.4s"].map((delay, i) => (
                  <span
                    key={i}
                    className="w-1.5 h-1.5 rounded-full bg-[#cc785c]/70 animate-pulse"
                    style={{ animationDelay: String(delay) }}
                  />
                ))}
              </div>
              <span className="text-[11px] italic text-stone-400">
                Đang đối chiếu bước kế tiếp...
              </span>
            </div>
          )}

          {/* Done */}
          {!isLive && hasSteps && (
            <div className="flex items-center gap-2 mt-3 pl-2">
              {hasHardFailure ? (
                <>
                  <AlertTriangle className="w-3.5 h-3.5 text-red-500 flex-shrink-0" />
                  <span className="text-[11px] font-medium text-red-600 dark:text-red-500">
                    Có gián đoạn khi xử lý. Bạn thử gửi lại câu hỏi hoặc kiểm tra kết nối.
                  </span>
                </>
              ) : isSafeFallback ? (
                <>
                  <AlertTriangle className="w-3.5 h-3.5 text-amber-500 flex-shrink-0" />
                  <span className="text-[11px] font-medium text-stone-500 dark:text-stone-400">
                    Đã trả lời thận trọng vì nguồn dữ liệu chưa bao phủ đầy đủ tất cả chi tiết.
                  </span>
                </>
              ) : (
                <>
                  <CheckCircle className="w-3.5 h-3.5 text-emerald-500 flex-shrink-0" />
                  <span className="text-[11px] font-medium text-stone-500 dark:text-stone-400">
                    Xong — Câu trả lời đã được xác thực hoàn toàn dựa trên tài liệu lịch sử gốc.
                  </span>
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
