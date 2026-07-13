import React, { useState, useEffect, useRef } from "react";
import { benchmarkApi } from "@/lib/services/api";
import {
  Play, BarChart2, History, CheckCircle2, XCircle,
  Clock, Award, BookOpen, AlertOctagon, ChevronDown, ChevronUp, RefreshCw,
  Zap, TrendingUp
} from "lucide-react";

/* ──────────────────────────────────────────────
   Helpers
────────────────────────────────────────────── */
function passRateColor(rate: number) {
  if (rate >= 90) return "text-emerald-600";
  if (rate >= 70) return "text-amber-600";
  return "text-red-500";
}

function latencyColor(ms: number) {
  if (ms <= 3000) return "text-emerald-600";
  if (ms <= 6000) return "text-amber-600";
  return "text-red-500";
}

/* ──────────────────────────────────────────────
   Sub-components
────────────────────────────────────────────── */

function StatusBadge({ pass }: { pass: boolean }) {
  return pass ? (
    <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded-md">
      <CheckCircle2 className="w-3 h-3" /> Agent gate
    </span>
  ) : (
    <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-red-700 bg-red-50 border border-red-200 px-2 py-0.5 rounded-md">
      <XCircle className="w-3 h-3" /> Gate fail
    </span>
  );
}

function FinalBenchmarkBadge({ status }: { status?: string | null }) {
  const normalized = status || "UNSCORED";
  const styles = normalized === "PASS"
    ? "text-emerald-700 bg-emerald-50 border-emerald-200"
    : normalized === "FAIL"
      ? "text-red-700 bg-red-50 border-red-200"
      : "text-amber-700 bg-amber-50 border-amber-200";
  const Icon = normalized === "PASS" ? CheckCircle2 : normalized === "FAIL" ? XCircle : AlertOctagon;
  return (
    <span className={`inline-flex items-center gap-1 text-[11px] font-semibold border px-2 py-0.5 rounded-md ${styles}`}>
      <Icon className="w-3 h-3" /> Final {normalized}
    </span>
  );
}

function GroundTruthStatusBadge({ status }: { status?: string | null }) {
  if (!status) return null;
  const match = status === "MATCH";
  const partial = status === "PARTIAL";
  const styles = match
    ? "text-teal-700 bg-teal-50 border-teal-200"
    : partial
      ? "text-amber-700 bg-amber-50 border-amber-200"
      : "text-red-700 bg-red-50 border-red-200";
  return <span className={`inline-flex text-[11px] font-semibold border px-2 py-0.5 rounded-md ${styles}`}>GT {status}</span>;
}

function GroundTruthBadge({ correct, explanation }: { correct: boolean; explanation?: string }) {
  return correct ? (
    <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-teal-700 bg-teal-50 border border-teal-200 px-2 py-0.5 rounded-md" title={explanation}>
      <CheckCircle2 className="w-3 h-3" /> Khớp GT
    </span>
  ) : (
    <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-amber-700 bg-amber-50 border border-amber-200 px-2 py-0.5 rounded-md" title={explanation}>
      <XCircle className="w-3 h-3" /> Lệch GT
    </span>
  );
}

function RagasBar({ label, value }: { label: string; value: number | null | undefined }) {
  const pct = value !== null && value !== undefined ? Math.round(value * 100) : null;
  const color = pct === null ? "bg-gray-200" : pct >= 80 ? "bg-emerald-500" : pct >= 60 ? "bg-amber-400" : "bg-red-400";
  return (
    <div className="space-y-1">
      <div className="flex justify-between items-center text-[11px]">
        <span className="text-muted font-medium">{label}</span>
        <span className="font-mono font-bold text-ink">{pct !== null ? `${pct}%` : "—"}</span>
      </div>
      <div className="h-1.5 w-full bg-stone-100 rounded-full overflow-hidden">
        <div
          className={`h-full ${color} rounded-full transition-all duration-700`}
          style={{ width: pct !== null ? `${pct}%` : "0%" }}
        />
      </div>
    </div>
  );
}

interface ResultRowProps {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  r: any;
  idx: number;
  expandedIndex: number | null;
  setExpandedIndex: (i: number | null) => void;
}

function ResultRow({ r, idx, expandedIndex, setExpandedIndex }: ResultRowProps) {
  const isExpanded = expandedIndex === idx;
  const hasRagas = r.faithfulness !== undefined && r.faithfulness !== null
    || r.answer_correctness !== undefined && r.answer_correctness !== null
    || r.citation_precision !== undefined && r.citation_precision !== null;

  return (
    <div className="border-b border-stone-100 last:border-0 transition-colors hover:bg-stone-50/60">
      <button
        type="button"
        onClick={() => setExpandedIndex(isExpanded ? null : idx)}
        className="w-full text-left px-5 py-3.5 flex items-center gap-3 cursor-pointer"
      >
        {/* ID */}
        <span className="font-mono text-[11px] text-muted w-16 flex-shrink-0">{r.query_id}</span>

        {/* Question */}
        <span className="flex-1 min-w-0 text-sm font-medium text-ink truncate">{r.query_text}</span>

        {/* Stats */}
        <div className="hidden md:flex items-center gap-5 flex-shrink-0">
          <span className="font-mono text-xs text-muted w-10 text-center" title="Steps">{r.steps_count ?? "—"}</span>
          <span className="font-mono text-xs text-muted w-10 text-center" title="Tool calls">{r.tool_call_count ?? "—"}</span>
          <span className="font-mono text-xs text-muted w-10 text-center" title="Replans">{r.replan_count ?? "—"}</span>
          <span className={`font-mono text-xs font-semibold w-20 text-right ${latencyColor(r.latency_ms)}`}>{r.latency_ms} ms</span>
        </div>

        {/* Badges */}
        <div className="flex items-center gap-1.5 flex-shrink-0">
          <StatusBadge pass={r.gate_pass} />
          <FinalBenchmarkBadge status={r.final_benchmark_status} />
          {r.ground_truth_status ? (
            <GroundTruthStatusBadge status={r.ground_truth_status} />
          ) : r.factual_correctness !== undefined && r.factual_correctness !== null && (
            <GroundTruthBadge correct={r.factual_correctness} explanation={r.correctness_explanation} />
          )}
        </div>

        {/* Chevron */}
        <div className="w-4 flex-shrink-0 ml-1">
          {isExpanded ? <ChevronUp className="w-3.5 h-3.5 text-muted" /> : <ChevronDown className="w-3.5 h-3.5 text-muted" />}
        </div>
      </button>

      {isExpanded && (
        <div className="px-5 pb-5 pt-3 border-t border-stone-100 bg-stone-50/30 space-y-4 animate-fade-in">

          {/* ── Top row: Verdict chips + key numbers ── */}
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge pass={r.gate_pass} />
            <FinalBenchmarkBadge status={r.final_benchmark_status} />
            {r.ground_truth_status
              ? <GroundTruthStatusBadge status={r.ground_truth_status} />
              : r.factual_correctness !== undefined && r.factual_correctness !== null && (
                  <GroundTruthBadge correct={r.factual_correctness} explanation={r.correctness_explanation} />
                )
            }
            <span className="ml-auto text-xs text-muted font-mono">{r.latency_ms} ms · {r.steps_count ?? 0} steps · {r.tool_call_count ?? 0} tools · {r.replan_count ?? 0} replans</span>
          </div>

          {/* ── Answer comparison ── */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <span className="block text-[10px] font-bold text-[#cc785c] uppercase tracking-widest">Câu trả lời tạo ra</span>
              <div className="bg-white border border-stone-200 rounded-xl p-3.5 text-sm leading-relaxed whitespace-pre-wrap text-ink font-sans min-h-[80px]">
                {r.generated_answer || <span className="text-muted italic">Không có dữ liệu</span>}
              </div>
            </div>
            <div className="space-y-1.5">
              <span className="block text-[10px] font-bold text-muted uppercase tracking-widest">Đáp án chuẩn (Human-verified)</span>
              <div className="bg-white border border-stone-200 rounded-xl p-3.5 text-sm leading-relaxed whitespace-pre-wrap text-muted font-sans min-h-[80px]">
                {r.ground_truth || <span className="italic">—</span>}
              </div>
            </div>
          </div>

          {/* ── LLM Explanation ── */}
          {r.correctness_explanation && (
            <div className="flex gap-2.5 bg-amber-50 border border-amber-200 rounded-xl px-4 py-3 text-xs leading-relaxed text-amber-900">
              <span className="text-amber-500 font-bold mt-0.5">💬</span>
              <p><strong className="font-semibold">Giám khảo LLM:</strong> {r.correctness_explanation}</p>
            </div>
          )}

          {/* ── Stats grid ── */}
          <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-2">
            {[
              { label: "Required facts", value: `${r.required_fact_matched ?? 0}/${r.required_fact_total ?? 0}` },
              { label: "Mode", value: r.actual_mode ?? "—" },
              { label: "Cache", value: r.cache_status ?? "—" },
              { label: "Tool quality", value: `${r.invalid_tool_call_count ?? 0} invalid · ${r.unnecessary_tool_call_count ?? 0} unnecessary` },
              { label: "Internal support", value: r.internal_weighted_support != null ? `${Math.round(r.internal_weighted_support * 100)}%` : "—" },
              { label: "External support", value: r.external_weighted_support != null ? `${Math.round(r.external_weighted_support * 100)}%` : "—" },
            ].map(({ label, value }) => (
              <div key={label} className="bg-white border border-stone-200 rounded-xl px-3 py-2.5">
                <span className="block text-[10px] text-muted font-medium uppercase tracking-wider mb-0.5">{label}</span>
                <span className="text-xs font-semibold text-ink font-mono">{value}</span>
              </div>
            ))}
          </div>

          {/* ── Missing facts warning ── */}
          {r.missing_required_facts?.length > 0 && (
            <div className="bg-red-50 border border-red-200 rounded-xl px-4 py-2.5 text-xs text-red-800">
              <strong className="font-semibold">Thiếu facts:</strong> {r.missing_required_facts.join(", ")}
            </div>
          )}

          {/* ── External issues warning ── */}
          {((r.external_unsupported_critical_count ?? 0) > 0 || (r.external_unsupported_supporting_count ?? 0) > 0 || (r.external_unsupported_contextual_count ?? 0) > 0 || r.verifier_false_negative) && (
            <div className="bg-red-50 border border-red-200 rounded-xl px-4 py-2.5 text-xs text-red-800">
              {r.external_unsupported_critical_count > 0 && (
                <span><strong className="font-semibold">{r.external_unsupported_critical_count}</strong> unsupported critical claims. </span>
              )}
              {(r.external_unsupported_supporting_count ?? 0) > 0 && (
                <span><strong className="font-semibold">{r.external_unsupported_supporting_count}</strong> unsupported supporting claims. </span>
              )}
              {(r.external_unsupported_contextual_count ?? 0) > 0 && (
                <span><strong className="font-semibold">{r.external_unsupported_contextual_count}</strong> unsupported contextual claims. </span>
              )}
              {r.verifier_false_negative && (
                <span>Internal verifier: <strong className="font-semibold">false negative</strong>.</span>
              )}
            </div>
          )}

          {/* ── RAGAS metrics ── */}
          {hasRagas && (
            <div className="bg-white border border-stone-200 rounded-xl p-4">
              <span className="block text-[10px] font-bold text-muted uppercase tracking-widest mb-3">Chỉ số RAGAS</span>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <RagasBar label="Faithfulness" value={r.faithfulness} />
                <RagasBar label="Answer correctness" value={r.answer_correctness} />
                <RagasBar label="Citation precision" value={r.citation_precision} />
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* ──────────────────────────────────────────────
   KPI Card
────────────────────────────────────────────── */
function KpiCard({
  label, value, unit, icon, accent, loading
}: {
  label: string;
  value: string | number;
  unit?: string;
  icon: React.ReactNode;
  accent: string;
  loading?: boolean;
}) {
  return (
    <div className="relative bg-white border border-stone-200 rounded-2xl p-5 shadow-[0_2px_8px_rgba(0,0,0,0.04)] overflow-hidden group hover:shadow-[0_4px_16px_rgba(0,0,0,0.08)] transition-shadow duration-200">
      {/* Subtle ambient glow */}
      <div className={`absolute top-0 right-0 w-24 h-24 rounded-full opacity-10 blur-2xl pointer-events-none ${accent}`} />
      <div className="flex items-start justify-between mb-4">
        <span className="text-xs font-semibold text-muted uppercase tracking-wider">{label}</span>
        <div className={`p-2 rounded-xl ${accent} bg-opacity-10`}>{icon}</div>
      </div>
      {loading ? (
        <div className="h-8 w-20 bg-stone-100 rounded-md animate-pulse" />
      ) : (
        <div className="flex items-baseline gap-1">
          <span className="text-3xl font-bold font-mono tracking-tight text-ink">{value}</span>
          {unit && <span className="text-sm text-muted font-medium">{unit}</span>}
        </div>
      )}
    </div>
  );
}

/* ──────────────────────────────────────────────
   Main Page
────────────────────────────────────────────── */
export function BenchmarkPage() {
  const [activeTab, setActiveTab] = useState<"new_run" | "history">("new_run");
  const [limit, setLimit] = useState(10);
  const [modeFilter, setModeFilter] = useState("all");
  const [difficultyFilter, setDifficultyFilter] = useState("all");

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [runs, setRuns] = useState<any[]>([]);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [selectedRun, setSelectedRun] = useState<any | null>(null);

  const [currentRunId, setCurrentRunId] = useState<string | null>(null);
  const [runStatus, setRunStatus] = useState<"idle" | "running" | "completed" | "failed">("idle");
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [currentResults, setCurrentResults] = useState<any[]>([]);
  const [expandedIndex, setExpandedIndex] = useState<number | null>(null);

  const abortControllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    fetchHistory();
    return () => {
      if (abortControllerRef.current) abortControllerRef.current.abort();
    };
  }, []);

  const fetchHistory = async () => {
    try {
      const data = await benchmarkApi.listRuns();
      setRuns(data.runs || []);
    } catch (e) {
      console.error(e);
    }
  };

  const handleStartBenchmark = async () => {
    setRunStatus("running");
    setCurrentResults([]);
    setExpandedIndex(null);
    if (abortControllerRef.current) abortControllerRef.current.abort();
    abortControllerRef.current = new AbortController();

    try {
      const run = await benchmarkApi.startRun({
        limit,
        mode_filter: modeFilter,
        difficulty_filter: difficultyFilter,
        cache_policy: "cold"
      });
      setCurrentRunId(run.id);

      benchmarkApi.streamRun(run.id, (event) => {
        if (event.type === "query_result") {
          setCurrentResults((prev) => {
            const exists = prev.some((r) => r.query_id === event.query_id);
            if (exists) return prev;
            return [...prev, event];
          });
        } else if (event.type === "done") {
          setRunStatus(event.status === "aborted" ? "idle" : "completed");
          fetchHistory();
        }
      }, abortControllerRef.current.signal).catch((err) => {
        console.error("SSE stream error", err);
      });
    } catch (err) {
      setRunStatus("failed");
      alert(err instanceof Error ? err.message : "Khởi chạy benchmark thất bại.");
    }
  };

  const handleStopBenchmark = async () => {
    if (!currentRunId) return;
    try {
      await benchmarkApi.stopRun(currentRunId);
      setRunStatus("idle");
      fetchHistory();
    } catch {
      alert("Không thể dừng phiên benchmark.");
    }
  };

  const handleViewHistoricalDetail = async (runId: string) => {
    try {
      const res = await benchmarkApi.getRun(runId);
      setSelectedRun(res);
      setActiveTab("history");
    } catch {
      alert("Không thể tải thông tin chi tiết phiên chạy.");
    }
  };

  // KPI Calculations helper
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const getKpis = (resultsList: any[]) => {
    if (resultsList.length === 0) return { internalGateRate: 0, finalPassRate: 0, gtMatchRate: 0, avgLatency: 0, externalUnsupported: 0, falseGatePasses: 0 };
    const gatePassed = resultsList.filter(r => r.gate_pass).length;
    const finalPassed = resultsList.filter(r => r.final_benchmark_status === "PASS").length;
    const gtMatched = resultsList.filter(r => r.ground_truth_status === "MATCH").length;
    const latencySum = resultsList.reduce((acc, r) => acc + r.latency_ms, 0);
    const externalUnsupported = resultsList.reduce((acc, r) => acc + (r.external_unsupported_critical_count || 0), 0);
    const falseGatePasses = resultsList.filter(r => r.verifier_false_negative).length;

    return {
      internalGateRate: Math.round((gatePassed / resultsList.length) * 100),
      finalPassRate: Math.round((finalPassed / resultsList.length) * 100),
      gtMatchRate: Math.round((gtMatched / resultsList.length) * 100),
      avgLatency: Math.round(latencySum / resultsList.length),
      externalUnsupported,
      falseGatePasses
    };
  };

  const kpis = getKpis(currentResults);
  const isRunning = runStatus === "running";
  const remainingSkeletons = isRunning && currentResults.length < Number(limit)
    ? Array.from({ length: Math.max(0, Number(limit) - currentResults.length) })
    : [];

  return (
    <main className="p-6 space-y-6">

      {/* ── Page header ── */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-[22px] font-bold tracking-tight text-ink" style={{ fontFamily: "var(--font-heading)" }}>
            Benchmark Dashboard
          </h1>
          <p className="text-muted text-[13px] mt-0.5">Đánh giá độ trễ và chất lượng câu trả lời lịch sử — 100% real API calls</p>
        </div>
        <div className="flex-shrink-0 flex bg-stone-100 rounded-xl p-1 gap-0.5">
          <button
            onClick={() => { setActiveTab("new_run"); setSelectedRun(null); }}
            className={`flex items-center gap-1.5 px-4 py-2 rounded-lg text-[13px] font-semibold cursor-pointer border-0 transition-all duration-150 ${activeTab === "new_run" ? "bg-white text-ink shadow-sm" : "bg-transparent text-muted hover:text-ink"}`}
          >
            <Zap className="w-3.5 h-3.5" /> Chạy mới
          </button>
          <button
            onClick={() => setActiveTab("history")}
            className={`flex items-center gap-1.5 px-4 py-2 rounded-lg text-[13px] font-semibold cursor-pointer border-0 transition-all duration-150 ${activeTab === "history" ? "bg-white text-ink shadow-sm" : "bg-transparent text-muted hover:text-ink"}`}
          >
            <History className="w-3.5 h-3.5" /> Lịch sử
          </button>
        </div>
      </div>

      {/* ══ TAB: New Run ══ */}
      {activeTab === "new_run" && (
        <div className="space-y-5">

          {/* Config card */}
          <div className="bg-white border border-stone-200 rounded-2xl p-5 shadow-[0_2px_8px_rgba(0,0,0,0.04)] space-y-4">
            <h2 className="text-sm font-semibold text-ink">Cấu hình phiên đánh giá</h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 items-end">
              <div className="space-y-1.5">
                <label className="block text-[11px] font-semibold text-muted uppercase tracking-wider">Số câu hỏi</label>
                <select
                  value={limit}
                  onChange={(e) => setLimit(Number(e.target.value))}
                  disabled={isRunning}
                  className="w-full bg-stone-50 border border-stone-200 rounded-xl px-3 py-2.5 text-sm outline-none focus:border-[#cc785c] focus:ring-2 focus:ring-[#cc785c]/10 disabled:opacity-50 disabled:cursor-not-allowed transition-all"
                >
                  <option value={5}>5 câu ngẫu nhiên</option>
                  <option value={10}>10 câu ngẫu nhiên</option>
                  <option value={20}>20 câu ngẫu nhiên</option>
                  <option value={50}>50 câu ngẫu nhiên</option>
                  <option value={100}>100 câu ngẫu nhiên</option>
                  <option value={200}>Toàn bộ (200 câu)</option>
                </select>
              </div>
              <div className="space-y-1.5">
                <label className="block text-[11px] font-semibold text-muted uppercase tracking-wider">Chế độ</label>
                <select
                  value={modeFilter}
                  onChange={(e) => setModeFilter(e.target.value)}
                  disabled={isRunning}
                  className="w-full bg-stone-50 border border-stone-200 rounded-xl px-3 py-2.5 text-sm outline-none focus:border-[#cc785c] focus:ring-2 focus:ring-[#cc785c]/10 disabled:opacity-50 disabled:cursor-not-allowed transition-all"
                >
                  <option value="all">Tất cả chế độ</option>
                  <option value="fast">Fast mode</option>
                  <option value="adaptive">Adaptive mode</option>
                </select>
              </div>
              <div className="space-y-1.5">
                <label className="block text-[11px] font-semibold text-muted uppercase tracking-wider">Độ khó</label>
                <select
                  value={difficultyFilter}
                  onChange={(e) => setDifficultyFilter(e.target.value)}
                  disabled={isRunning}
                  className="w-full bg-stone-50 border border-stone-200 rounded-xl px-3 py-2.5 text-sm outline-none focus:border-[#cc785c] focus:ring-2 focus:ring-[#cc785c]/10 disabled:opacity-50 disabled:cursor-not-allowed transition-all"
                >
                  <option value="all">Tất cả độ khó</option>
                  <option value="easy">Easy</option>
                  <option value="medium">Medium</option>
                  <option value="hard">Hard</option>
                </select>
              </div>
              <div className="space-y-1.5">
                <label className="block text-[11px] font-semibold text-muted uppercase tracking-wider">Thao tác</label>
                {isRunning ? (
                  <div className="flex gap-2">
                    <div className="flex-1 h-[42px] bg-[#cc785c]/8 text-[#cc785c] font-semibold rounded-xl flex items-center justify-center gap-2 border border-[#cc785c]/20 text-sm select-none">
                      <RefreshCw className="animate-spin w-3.5 h-3.5" />
                      <span>{currentResults.length}/{limit}</span>
                    </div>
                    <button
                      onClick={handleStopBenchmark}
                      className="px-4 h-[42px] bg-red-600 hover:bg-red-700 active:scale-[0.97] text-white font-semibold rounded-xl cursor-pointer transition-all duration-150 text-sm flex-shrink-0 border-0 shadow-sm"
                    >
                      Dừng
                    </button>
                  </div>
                ) : (
                  <button
                    onClick={handleStartBenchmark}
                    className="w-full h-[42px] bg-[#cc785c] hover:bg-[#b86246] active:scale-[0.98] text-white font-semibold rounded-xl cursor-pointer transition-all duration-150 flex items-center justify-center gap-2 border-0 shadow-sm text-sm"
                  >
                    <Play className="w-3.5 h-3.5" /> Bắt đầu benchmark
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* KPI Cards — chỉ hiện khi đã có ít nhất 1 kết quả */}
          {currentResults.length > 0 && (
            <div className="grid grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
              <KpiCard
                label="Final Benchmark"
                value={`${kpis.finalPassRate}%`}
                icon={<Award className="w-4 h-4 text-emerald-600" />}
                accent="bg-emerald-400"
                loading={currentResults.length === 0 && isRunning}
              />
              <KpiCard
                label="Internal Gate"
                value={`${kpis.internalGateRate}%`}
                icon={<CheckCircle2 className="w-4 h-4 text-blue-500" />}
                accent="bg-blue-400"
                loading={currentResults.length === 0 && isRunning}
              />
              <KpiCard
                label="GT Match"
                value={`${kpis.gtMatchRate}%`}
                icon={<TrendingUp className="w-4 h-4 text-teal-600" />}
                accent="bg-teal-400"
                loading={currentResults.length === 0 && isRunning}
              />
              <KpiCard
                label="Avg Latency"
                value={kpis.avgLatency}
                unit="ms"
                icon={<Clock className="w-4 h-4 text-blue-500" />}
                accent="bg-blue-400"
                loading={currentResults.length === 0 && isRunning}
              />
              <KpiCard
                label="External unsupported"
                value={kpis.externalUnsupported}
                icon={<AlertOctagon className="w-4 h-4 text-red-500" />}
                accent="bg-red-400"
                loading={currentResults.length === 0 && isRunning}
              />
              <KpiCard
                label="False gate pass"
                value={kpis.falseGatePasses}
                icon={<XCircle className="w-4 h-4 text-amber-600" />}
                accent="bg-amber-400"
                loading={currentResults.length === 0 && isRunning}
              />
            </div>
          )}

          {/* Results table */}
          {(currentResults.length > 0 || isRunning) && (
            <div className="bg-white border border-stone-200 rounded-2xl shadow-[0_2px_8px_rgba(0,0,0,0.04)] overflow-hidden">
              {/* Table header bar */}
              <div className="px-5 py-3.5 border-b border-stone-100 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <h3 className="text-sm font-semibold text-ink">
                    {isRunning && currentResults.length === 0 ? "Đang khởi tạo..." : "Kết quả chạy live"}
                  </h3>
                  {isRunning && currentResults.length === 0 && (
                    <RefreshCw className="w-3.5 h-3.5 text-muted animate-spin" />
                  )}
                </div>
                <span className="text-xs font-mono text-muted bg-stone-100 px-2.5 py-1 rounded-full">
                  {currentResults.length} / {limit}
                </span>
              </div>

              {/* Column header */}
              <div className="hidden md:flex px-5 py-2 bg-stone-50 text-[11px] font-semibold text-muted uppercase tracking-wider border-b border-stone-100 items-center gap-3">
                <span className="w-16 flex-shrink-0">ID</span>
                <span className="flex-1">Câu hỏi</span>
                <div className="flex items-center gap-5 flex-shrink-0">
                  <span className="w-10 text-center">Steps</span>
                  <span className="w-10 text-center">Tools</span>
                  <span className="w-10 text-center">Replans</span>
                  <span className="w-20 text-right">Độ trễ</span>
                </div>
                <span className="w-36 flex-shrink-0 text-left pl-1">Trạng thái</span>
                <span className="w-4 flex-shrink-0" />
              </div>

              {/* Rows */}
              <div className="divide-y divide-stone-100 overflow-y-auto max-h-[520px]">
                {currentResults.map((r, idx) => (
                  <ResultRow
                    key={r.query_id}
                    r={r}
                    idx={idx}
                    expandedIndex={expandedIndex}
                    setExpandedIndex={setExpandedIndex}
                  />
                ))}
                {remainingSkeletons.map((_, i) => (
                  <div key={`sk-${i}`} className="px-5 py-3.5 flex items-center gap-3 animate-pulse">
                    <div className="h-4 bg-stone-100 rounded w-16 flex-shrink-0" />
                    <div className="h-4 bg-stone-100 rounded flex-1" />
                    <div className="hidden md:flex gap-5">
                      <div className="h-4 bg-stone-100 rounded w-10" />
                      <div className="h-4 bg-stone-100 rounded w-10" />
                      <div className="h-4 bg-stone-100 rounded w-10" />
                      <div className="h-4 bg-stone-100 rounded w-20" />
                    </div>
                    <div className="h-5 bg-stone-100 rounded w-16" />
                    <div className="h-3 w-3 bg-stone-100 rounded" />
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Empty state when nothing has run yet */}
          {runStatus === "idle" && currentResults.length === 0 && (
            <div className="bg-white border border-dashed border-stone-200 rounded-2xl py-16 flex flex-col items-center justify-center text-center gap-3">
              <div className="w-12 h-12 rounded-2xl bg-stone-100 flex items-center justify-center">
                <BarChart2 className="w-6 h-6 text-muted" />
              </div>
              <div>
                <p className="text-sm font-semibold text-ink">Chưa có dữ liệu</p>
                <p className="text-xs text-muted mt-1">Chọn cấu hình và nhấn "Bắt đầu benchmark" để chạy đánh giá.</p>
              </div>
            </div>
          )}
        </div>
      )}

      {/* ══ TAB: History ══ */}
      {activeTab === "history" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">

          {/* Run list */}
          <div className="lg:col-span-1 bg-white border border-stone-200 rounded-2xl shadow-[0_2px_8px_rgba(0,0,0,0.04)] overflow-hidden flex flex-col">
            <div className="px-5 py-4 border-b border-stone-100">
              <h3 className="text-sm font-semibold text-ink">Lịch sử đánh giá</h3>
              <p className="text-[11px] text-muted mt-0.5">{runs.length} phiên chạy</p>
            </div>
            <div className="divide-y divide-stone-100 overflow-y-auto flex-1 max-h-[600px]">
              {runs.length === 0 && (
                <div className="p-8 text-center text-xs text-muted">
                  Chưa có phiên nào được ghi lại.
                </div>
              )}
              {runs.map((run) => {
                const finalPassRate = run.final_benchmark_pass_rate !== null && run.final_benchmark_pass_rate !== undefined
                  ? Math.round(run.final_benchmark_pass_rate * 100)
                  : null;
                const isSelected = selectedRun?.run?.id === run.id;
                return (
                  <button
                    type="button"
                    key={run.id}
                    onClick={() => handleViewHistoricalDetail(run.id)}
                    className={`w-full text-left px-4 py-3.5 hover:bg-stone-50 transition-colors duration-100 border-0 cursor-pointer ${isSelected ? "bg-[#cc785c]/5 border-l-2 border-l-[#cc785c]" : ""}`}
                  >
                    <div className="flex items-center justify-between mb-1">
                      <span className="text-[10px] font-bold text-[#cc785c] uppercase tracking-wider truncate max-w-[160px]">
                        {run.provider} / {run.model}
                      </span>
                      <span className="text-[10px] text-muted flex-shrink-0 ml-2">
                        {new Date(run.created_at).toLocaleDateString("vi-VN")}
                      </span>
                    </div>
                    <span className="block font-semibold text-[13px] text-ink font-mono mb-1.5">{run.id.slice(0, 8)}…</span>
                    <div className="flex items-center gap-3">
                      <span className="text-[11px] text-muted">{run.total_queries} câu</span>
                      {finalPassRate !== null && (
                        <span className={`text-[11px] font-semibold ${passRateColor(finalPassRate)}`}>
                          {finalPassRate}% final
                        </span>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Detail pane */}
          <div className="lg:col-span-2 space-y-5">
            {selectedRun ? (
              <div className="space-y-5 animate-fade-in">

                {/* Run KPIs */}
                <div className="bg-white border border-stone-200 rounded-2xl p-5 shadow-[0_2px_8px_rgba(0,0,0,0.04)]">
                  <div className="flex items-center justify-between mb-4">
                    <div>
                      <h3 className="text-sm font-semibold text-ink">
                        Phiên <span className="font-mono">{selectedRun.run.id.slice(0, 8)}…</span>
                      </h3>
                      <p className="text-[11px] text-muted mt-0.5">
                        {selectedRun.run.provider} / {selectedRun.run.model}
                      </p>
                    </div>
                    <span className={`text-[10px] font-bold px-2.5 py-1 rounded-lg uppercase tracking-wider ${selectedRun.run.status === "completed" ? "bg-emerald-50 text-emerald-700 border border-emerald-200" : "bg-red-50 text-red-700 border border-red-200"}`}>
                      {selectedRun.run.status}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                    {[
                      {
                        label: "Final benchmark",
                        value: selectedRun.run.final_benchmark_pass_rate !== null && selectedRun.run.final_benchmark_pass_rate !== undefined ? `${Math.round(selectedRun.run.final_benchmark_pass_rate * 100)}%` : "—",
                        icon: <TrendingUp className="w-3.5 h-3.5 text-emerald-600" />
                      },
                      {
                        label: "Internal gate",
                        value: selectedRun.run.internal_gate_pass_rate !== null && selectedRun.run.internal_gate_pass_rate !== undefined ? `${Math.round(selectedRun.run.internal_gate_pass_rate * 100)}%` : "—",
                        icon: <CheckCircle2 className="w-3.5 h-3.5 text-blue-500" />
                      },
                      {
                        label: "Avg latency",
                        value: `${Math.round(selectedRun.run.average_latency_ms || 0)} ms`,
                        icon: <Clock className="w-3.5 h-3.5 text-blue-500" />
                      },
                      {
                        label: "GT match",
                        value: selectedRun.run.ground_truth_match_rate !== null && selectedRun.run.ground_truth_match_rate !== undefined ? `${Math.round(selectedRun.run.ground_truth_match_rate * 100)}%` : "—",
                        icon: <BookOpen className="w-3.5 h-3.5 text-violet-500" />
                      },
                      {
                        label: "False gate pass",
                        value: selectedRun.run.false_gate_pass_rate !== null && selectedRun.run.false_gate_pass_rate !== undefined ? `${Math.round(selectedRun.run.false_gate_pass_rate * 100)}%` : "—",
                        icon: <AlertOctagon className="w-3.5 h-3.5 text-red-500" />
                      },
                    ].map((item) => (
                      <div key={item.label} className="bg-stone-50 rounded-xl p-3.5 space-y-1.5">
                        <div className="flex items-center gap-1.5">
                          {item.icon}
                          <span className="text-[10px] font-semibold text-muted uppercase tracking-wider">{item.label}</span>
                        </div>
                        <span className="block text-xl font-bold font-mono text-ink">{item.value}</span>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Result rows */}
                <div className="bg-white border border-stone-200 rounded-2xl shadow-[0_2px_8px_rgba(0,0,0,0.04)] overflow-hidden">
                  {/* Column header */}
                  <div className="hidden md:flex px-5 py-2 bg-stone-50 text-[11px] font-semibold text-muted uppercase tracking-wider border-b border-stone-100 items-center gap-3">
                    <span className="w-16 flex-shrink-0">ID</span>
                    <span className="flex-1">Câu hỏi</span>
                    <div className="flex items-center gap-5 flex-shrink-0">
                      <span className="w-10 text-center">Steps</span>
                      <span className="w-10 text-center">Tools</span>
                      <span className="w-10 text-center">Replans</span>
                      <span className="w-20 text-right">Độ trễ</span>
                    </div>
                    <span className="w-36 flex-shrink-0 text-left pl-1">Trạng thái</span>
                    <span className="w-4 flex-shrink-0" />
                  </div>
                  <div className="divide-y divide-stone-100">
                    {/* eslint-disable-next-line @typescript-eslint/no-explicit-any */}
                    {selectedRun.results.map((r: any, idx: number) => (
                      <ResultRow
                        key={r.id}
                        r={r}
                        idx={idx}
                        expandedIndex={expandedIndex}
                        setExpandedIndex={setExpandedIndex}
                      />
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              <div className="bg-white border border-dashed border-stone-200 rounded-2xl py-20 flex flex-col items-center justify-center text-center gap-3 shadow-[0_2px_8px_rgba(0,0,0,0.04)]">
                <div className="w-12 h-12 rounded-2xl bg-stone-100 flex items-center justify-center">
                  <BarChart2 className="w-6 h-6 text-muted" />
                </div>
                <div>
                  <p className="text-sm font-semibold text-ink">Chọn một phiên để xem chi tiết</p>
                  <p className="text-xs text-muted mt-1">Nhấn vào phiên chạy ở bên trái để hiển thị kết quả đầy đủ.</p>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </main>
  );
}
