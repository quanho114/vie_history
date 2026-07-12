import React, { useState, useEffect, useRef } from "react";
import { benchmarkApi } from "@/lib/services/api";
import { 
  Play, BarChart2, History, CheckCircle2, XCircle, 
  Clock, Award, BookOpen, AlertOctagon, ChevronDown, ChevronUp, RefreshCw 
} from "lucide-react";

export function BenchmarkPage() {
  const [activeTab, setActiveTab] = useState<"new_run" | "history">("new_run");
  const [limit, setLimit] = useState(10);
  const [modeFilter, setModeFilter] = useState("all");
  const [difficultyFilter, setDifficultyFilter] = useState("all");

  const [runs, setRuns] = useState<any[]>([]);
  const [selectedRun, setSelectedRun] = useState<any | null>(null);
  
  const [currentRunId, setCurrentRunId] = useState<string | null>(null);
  const [runStatus, setRunStatus] = useState<"idle" | "running" | "completed" | "failed">("idle");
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
        difficulty_filter: difficultyFilter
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
    } catch (err) {
      alert("Không thể dừng phiên benchmark.");
    }
  };

  const handleViewHistoricalDetail = async (runId: string) => {
    try {
      const res = await benchmarkApi.getRun(runId);
      setSelectedRun(res);
      setActiveTab("history"); // Focus on historical view
    } catch (e) {
      alert("Không thể tải thông tin chi tiết phiên chạy.");
    }
  };

  // KPI Calculations helper
  const getKpis = (resultsList: any[]) => {
    if (resultsList.length === 0) return { passRate: 0, avgLatency: 0, avgCoverage: 0, unsupportedCount: 0 };
    const passed = resultsList.filter(r => r.gate_pass).length;
    const latencySum = resultsList.reduce((acc, r) => acc + r.latency_ms, 0);
    const coverageSum = resultsList.reduce((acc, r) => acc + (r.citation_coverage || 0), 0);
    const unsupported = resultsList.reduce((acc, r) => acc + (r.unsupported_critical_count || 0), 0);

    return {
      passRate: Math.round((passed / resultsList.length) * 100),
      avgLatency: Math.round(latencySum / resultsList.length),
      avgCoverage: Math.round((coverageSum / resultsList.length) * 100),
      unsupportedCount: unsupported
    };
  };

  const kpis = getKpis(currentResults);

  return (
    <div className="p-6 max-w-7xl mx-auto space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-serif font-bold text-ink">Benchmark Dashboard</h1>
          <p className="text-muted text-sm mt-1">Đánh giá độ trễ và chất lượng câu trả lời lịch sử thực tế (100% Real API)</p>
        </div>
        <div className="flex border border-hairline rounded-lg p-1 bg-surface-soft/40">
          <button
            onClick={() => { setActiveTab("new_run"); setSelectedRun(null); }}
            className={`flex items-center gap-1.5 px-4 py-1.5 rounded-md text-sm font-semibold cursor-pointer border-0 transition-colors ${activeTab === "new_run" ? "bg-[#cc785c] text-white shadow-sm" : "bg-transparent text-muted hover:text-ink"}`}
          >
            <Play className="w-4 h-4" /> Chạy Đánh Giá
          </button>
          <button
            onClick={() => setActiveTab("history")}
            className={`flex items-center gap-1.5 px-4 py-1.5 rounded-md text-sm font-semibold cursor-pointer border-0 transition-colors ${activeTab === "history" ? "bg-[#cc785c] text-white shadow-sm" : "bg-transparent text-muted hover:text-ink"}`}
          >
            <History className="w-4 h-4" /> Lịch sử Benchmark
          </button>
        </div>
      </div>

      {activeTab === "new_run" && (
        <div className="space-y-6">
          {/* Cấu hình Run */}
          <div className="bg-surface border border-hairline rounded-xl p-5 shadow-sm space-y-4">
            <h2 className="text-lg font-serif font-bold text-ink">Cấu hình Phiên đánh giá</h2>
            <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
              <div>
                <label className="block text-xs font-bold text-muted mb-1.5">Số lượng câu hỏi</label>
                <select value={limit} onChange={(e) => setLimit(Number(e.target.value))} className="w-full bg-surface-soft/40 border border-hairline rounded-lg px-3 py-2 text-sm outline-none focus:border-[#cc785c]">
                  <option value={5}>5 câu ngẫu nhiên</option>
                  <option value={10}>10 câu ngẫu nhiên</option>
                  <option value={20}>20 câu ngẫu nhiên</option>
                  <option value={50}>50 câu ngẫu nhiên</option>
                  <option value={100}>100 câu ngẫu nhiên</option>
                  <option value={200}>Toàn bộ (200 câu)</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-bold text-muted mb-1.5">Lọc theo Chế độ (Mode)</label>
                <select value={modeFilter} onChange={(e) => setModeFilter(e.target.value)} className="w-full bg-surface-soft/40 border border-hairline rounded-lg px-3 py-2 text-sm outline-none focus:border-[#cc785c]">
                  <option value="all">Tất cả chế độ</option>
                  <option value="fast">Chỉ Fast Mode</option>
                  <option value="adaptive">Chỉ Adaptive Mode</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-bold text-muted mb-1.5">Lọc theo Độ khó</label>
                <select value={difficultyFilter} onChange={(e) => setDifficultyFilter(e.target.value)} className="w-full bg-surface-soft/40 border border-hairline rounded-lg px-3 py-2 text-sm outline-none focus:border-[#cc785c]">
                  <option value="all">Tất cả độ khó</option>
                  <option value="easy">Easy</option>
                  <option value="medium">Medium</option>
                  <option value="hard">Hard</option>
                </select>
              </div>
              <div className="flex items-end gap-2 w-full">
                {runStatus === "running" ? (
                  <>
                    <div className="flex-1 py-2.5 bg-[#cc785c]/10 text-[#cc785c] font-bold rounded-lg shadow-sm flex items-center justify-center gap-2 border border-[#cc785c]/20 select-none">
                      <RefreshCw className="animate-spin w-4 h-4" /> Đang chạy...
                    </div>
                    <button
                      onClick={handleStopBenchmark}
                      className="px-4 py-2.5 bg-red-600 hover:bg-red-700 text-white font-bold rounded-lg cursor-pointer transition-colors shadow-sm border-0 flex items-center gap-1.5"
                    >
                      Dừng
                    </button>
                  </>
                ) : (
                  <button
                    onClick={handleStartBenchmark}
                    className="w-full py-2.5 bg-[#cc785c] hover:bg-[#b05e43] text-white font-bold rounded-lg cursor-pointer transition-colors shadow-sm flex items-center justify-center gap-2 border-0"
                  >
                    <Play className="w-4 h-4" /> Bắt đầu Benchmark
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* Trực quan KPI */}
          {currentResults.length > 0 && (
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="bg-surface border border-hairline rounded-xl p-4 flex items-center gap-4 shadow-sm">
                <div className="p-3 rounded-lg bg-green-500/10 text-green-500"><Award className="w-6 h-6" /></div>
                <div>
                  <span className="block text-xs text-muted font-bold">Pass Gate Rate</span>
                  <span className="text-xl font-bold font-mono">{kpis.passRate}%</span>
                </div>
              </div>
              <div className="bg-surface border border-hairline rounded-xl p-4 flex items-center gap-4 shadow-sm">
                <div className="p-3 rounded-lg bg-blue-500/10 text-blue-500"><Clock className="w-6 h-6" /></div>
                <div>
                  <span className="block text-xs text-muted font-bold">Avg Latency</span>
                  <span className="text-xl font-bold font-mono">{kpis.avgLatency} ms</span>
                </div>
              </div>
              <div className="bg-surface border border-hairline rounded-xl p-4 flex items-center gap-4 shadow-sm">
                <div className="p-3 rounded-lg bg-purple-500/10 text-purple-500"><BookOpen className="w-6 h-6" /></div>
                <div>
                  <span className="block text-xs text-muted font-bold">Avg Citations</span>
                  <span className="text-xl font-bold font-mono">{kpis.avgCoverage}%</span>
                </div>
              </div>
              <div className="bg-surface border border-hairline rounded-xl p-4 flex items-center gap-4 shadow-sm">
                <div className="p-3 rounded-lg bg-red-500/10 text-red-500"><AlertOctagon className="w-6 h-6" /></div>
                <div>
                  <span className="block text-xs text-muted font-bold">Unsupported Claims</span>
                  <span className="text-xl font-bold font-mono text-red-500">{kpis.unsupportedCount}</span>
                </div>
              </div>
            </div>
          )}

          {/* Bảng kết quả Live */}
          {currentResults.length > 0 && (
            <div className="bg-surface border border-hairline rounded-xl shadow-sm overflow-hidden">
              <div className="px-5 py-4 border-b border-hairline flex items-center justify-between bg-surface-soft/10">
                <h3 className="font-serif font-bold text-ink">Bảng kết quả chạy Live ({currentResults.length}/{limit})</h3>
              </div>
              <div className="divide-y divide-hairline">
                {currentResults.map((r, idx) => {
                  const isExpanded = expandedIndex === idx;
                  return (
                    <div key={r.query_id} className="transition-all hover:bg-surface-soft/10">
                      <div 
                        onClick={() => setExpandedIndex(isExpanded ? null : idx)}
                        className="px-5 py-4 flex items-center justify-between cursor-pointer select-none text-sm text-ink"
                      >
                        <div className="flex items-center gap-3 min-w-0 flex-1">
                          <span className="font-mono text-muted text-xs">{r.query_id}</span>
                          <span className="font-medium truncate">{r.query_text}</span>
                        </div>
                        <div className="flex items-center gap-6">
                          <span className="text-xs font-mono text-muted">{r.latency_ms} ms</span>
                          <div className="flex items-center gap-1.5">
                            {r.gate_pass ? (
                              <span className="flex items-center gap-1 text-xs font-bold text-green-600 bg-green-50 px-2 py-0.5 rounded-full"><CheckCircle2 className="w-3.5 h-3.5" /> Pass</span>
                            ) : (
                              <span className="flex items-center gap-1 text-xs font-bold text-red-600 bg-red-50 px-2 py-0.5 rounded-full"><XCircle className="w-3.5 h-3.5" /> Fail</span>
                            )}
                            {r.factual_correctness !== undefined && r.factual_correctness !== null && (
                              r.factual_correctness ? (
                                <span className="flex items-center gap-1 text-xs font-bold text-emerald-600 bg-emerald-50 px-2 py-0.5 rounded-full" title={r.correctness_explanation || undefined}><CheckCircle2 className="w-3.5 h-3.5" /> Khớp Ground Truth</span>
                              ) : (
                                <span className="flex items-center gap-1 text-xs font-bold text-amber-600 bg-amber-50 px-2 py-0.5 rounded-full" title={r.correctness_explanation || undefined}><XCircle className="w-3.5 h-3.5" /> Lệch Ground Truth</span>
                              )
                            )}
                          </div>
                          {isExpanded ? <ChevronUp className="w-4 h-4 text-muted" /> : <ChevronDown className="w-4 h-4 text-muted" />}
                        </div>
                      </div>
                      {isExpanded && (
                        <div className="px-5 pb-5 pt-1 grid grid-cols-1 md:grid-cols-2 gap-4 bg-surface-soft/10 border-t border-dashed border-hairline">
                          <div className="space-y-2">
                            <span className="block text-xs font-bold text-[#cc785c]">Generated Answer</span>
                            <div className="bg-surface p-3.5 border border-hairline rounded-lg text-sm leading-relaxed whitespace-pre-wrap font-sans text-ink">
                              {r.generated_answer || "N/A"}
                            </div>
                          </div>
                          <div className="space-y-2">
                            <span className="block text-xs font-bold text-muted">Ground Truth</span>
                            <div className="bg-surface p-3.5 border border-hairline rounded-lg text-sm leading-relaxed whitespace-pre-wrap font-sans text-muted">
                              {r.ground_truth}
                            </div>
                          </div>
                          {r.correctness_explanation && (
                            <div className="col-span-1 md:col-span-2 bg-[#cc785c]/5 border border-[#cc785c]/10 rounded-lg p-3 text-xs leading-relaxed text-ink">
                              <strong className="text-[#cc785c]">Đánh giá từ Giám khảo LLM:</strong> {r.correctness_explanation}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {activeTab === "history" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Danh sách runs */}
          <div className="lg:col-span-1 bg-surface border border-hairline rounded-xl shadow-sm overflow-hidden flex flex-col">
            <div className="px-5 py-4 border-b border-hairline bg-surface-soft/10">
              <h3 className="font-serif font-bold text-ink">Lịch sử đánh giá</h3>
            </div>
            <div className="divide-y divide-hairline overflow-y-auto max-h-[600px] flex-1">
              {runs.map((run) => (
                <div
                  key={run.id}
                  onClick={() => handleViewHistoricalDetail(run.id)}
                  className={`p-4 cursor-pointer hover:bg-surface-soft/30 transition-colors ${selectedRun?.run?.id === run.id ? "bg-[#cc785c]/5 border-l-4 border-l-[#cc785c]" : ""}`}
                >
                  <div className="flex items-center justify-between mb-1.5">
                    <span className="text-xs font-bold text-[#cc785c] uppercase tracking-wider">{run.provider} ({run.model})</span>
                    <span className="text-xs text-muted">{new Date(run.created_at).toLocaleDateString()}</span>
                  </div>
                  <span className="block font-medium text-sm text-ink mb-1">Phiên: {run.id.slice(0, 8)}...</span>
                  <div className="flex items-center gap-4 text-xs text-muted font-semibold">
                    <span>Số câu: {run.total_queries}</span>
                    <span>Tỉ lệ: {run.pass_rate ? `${Math.round(run.pass_rate * 100)}%` : "N/A"}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Chi tiết Run được chọn */}
          <div className="lg:col-span-2 space-y-6">
            {selectedRun ? (
              <div className="space-y-6 animate-fade-in">
                {/* Thống kê Run */}
                <div className="bg-surface border border-hairline rounded-xl p-5 shadow-sm space-y-4">
                  <div className="flex items-center justify-between">
                    <h3 className="text-lg font-serif font-bold text-ink">Chi tiết phiên: {selectedRun.run.id.slice(0, 8)}...</h3>
                    <span className={`text-xs px-2.5 py-0.5 rounded-full font-bold ${selectedRun.run.status === "completed" ? "bg-green-100 text-green-800" : "bg-red-100 text-red-800"}`}>{selectedRun.run.status.toUpperCase()}</span>
                  </div>
                  <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
                    <div className="bg-surface-soft/30 p-3 rounded-lg">
                      <span className="block text-[11px] font-bold text-muted uppercase">Pass Rate</span>
                      <span className="text-lg font-bold font-mono">{selectedRun.run.pass_rate ? `${Math.round(selectedRun.run.pass_rate * 100)}%` : "N/A"}</span>
                    </div>
                    <div className="bg-surface-soft/30 p-3 rounded-lg">
                      <span className="block text-[11px] font-bold text-muted uppercase">Avg Latency</span>
                      <span className="text-lg font-bold font-mono">{Math.round(selectedRun.run.average_latency_ms || 0)} ms</span>
                    </div>
                    <div className="bg-surface-soft/30 p-3 rounded-lg">
                      <span className="block text-[11px] font-bold text-muted uppercase">Avg Citation</span>
                      <span className="text-lg font-bold font-mono">{selectedRun.run.average_citation_coverage ? `${Math.round(selectedRun.run.average_citation_coverage * 100)}%` : "N/A"}</span>
                    </div>
                    <div className="bg-surface-soft/30 p-3 rounded-lg">
                      <span className="block text-[11px] font-bold text-muted uppercase">Unsupported</span>
                      <span className="text-lg font-bold font-mono text-red-500">{selectedRun.run.total_unsupported_critical}</span>
                    </div>
                  </div>
                </div>

                {/* Bảng chi tiết câu hỏi */}
                <div className="bg-surface border border-hairline rounded-xl shadow-sm overflow-hidden">
                  <div className="divide-y divide-hairline">
                    {selectedRun.results.map((r: any, idx: number) => {
                      const isExpanded = expandedIndex === idx;
                      return (
                        <div key={r.id} className="transition-all hover:bg-surface-soft/10">
                          <div 
                            onClick={() => setExpandedIndex(isExpanded ? null : idx)}
                            className="px-5 py-4 flex items-center justify-between cursor-pointer select-none text-sm text-ink"
                          >
                            <div className="flex items-center gap-3 min-w-0 flex-1">
                              <span className="font-mono text-muted text-xs">{r.query_id}</span>
                              <span className="font-medium truncate">{r.query_text}</span>
                            </div>
                            <div className="flex items-center gap-6">
                              <span className="text-xs font-mono text-muted">{r.latency_ms} ms</span>
                              <div className="flex items-center gap-1.5">
                                {r.gate_pass ? (
                                  <span className="flex items-center gap-1 text-xs font-bold text-green-600 bg-green-50 px-2 py-0.5 rounded-full"><CheckCircle2 className="w-3.5 h-3.5" /> Pass</span>
                                ) : (
                                  <span className="flex items-center gap-1 text-xs font-bold text-red-600 bg-red-50 px-2 py-0.5 rounded-full"><XCircle className="w-3.5 h-3.5" /> Fail</span>
                                )}
                                {r.factual_correctness !== undefined && r.factual_correctness !== null && (
                                  r.factual_correctness ? (
                                    <span className="flex items-center gap-1 text-xs font-bold text-emerald-600 bg-emerald-50 px-2 py-0.5 rounded-full" title={r.correctness_explanation || undefined}><CheckCircle2 className="w-3.5 h-3.5" /> Khớp Ground Truth</span>
                                  ) : (
                                    <span className="flex items-center gap-1 text-xs font-bold text-amber-600 bg-amber-50 px-2 py-0.5 rounded-full" title={r.correctness_explanation || undefined}><XCircle className="w-3.5 h-3.5" /> Lệch Ground Truth</span>
                                  )
                                )}
                              </div>
                              {isExpanded ? <ChevronUp className="w-4 h-4 text-muted" /> : <ChevronDown className="w-4 h-4 text-muted" />}
                            </div>
                          </div>
                          {isExpanded && (
                            <div className="px-5 pb-5 pt-1 grid grid-cols-1 md:grid-cols-2 gap-4 bg-surface-soft/10 border-t border-dashed border-hairline">
                              <div className="space-y-2">
                                <span className="block text-xs font-bold text-[#cc785c]">Generated Answer</span>
                                <div className="bg-surface p-3.5 border border-hairline rounded-lg text-sm leading-relaxed whitespace-pre-wrap font-sans text-ink">
                                  {r.generated_answer || "N/A"}
                                </div>
                              </div>
                              <div className="space-y-2">
                                <span className="block text-xs font-bold text-muted">Ground Truth</span>
                                <div className="bg-surface p-3.5 border border-hairline rounded-lg text-sm leading-relaxed whitespace-pre-wrap font-sans text-muted">
                                  {r.ground_truth}
                                </div>
                              </div>
                              {r.correctness_explanation && (
                                <div className="col-span-1 md:col-span-2 bg-[#cc785c]/5 border border-[#cc785c]/10 rounded-lg p-3 text-xs leading-relaxed text-ink">
                                  <strong className="text-[#cc785c]">Đánh giá từ Giám khảo LLM:</strong> {r.correctness_explanation}
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            ) : (
              <div className="bg-surface border border-hairline border-dashed rounded-xl p-12 text-center text-muted shadow-sm">
                <BarChart2 className="w-12 h-12 mx-auto mb-4 opacity-35" />
                <p className="text-sm font-medium">Vui lòng chọn một phiên chạy từ danh sách lịch sử để xem thông tin chi tiết.</p>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
