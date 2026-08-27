import { useState, useEffect, useRef, memo, useCallback } from "react";
import { cn } from "@/lib/utils/cn";
import {
  ChevronDown,
  Sparkles,
  Search,
  Calendar,
  GitCommit,
  Brain,
  ShieldCheck,
  CheckCircle2,
  AlertCircle,
  Loader2,
  Copy,
  Check,
  RefreshCw,
  FileText,
} from "lucide-react";
import type { ThoughtStep, ResponseTrace } from "@/types";

export interface AgentTraceItem {
  agent: string;
  action: string;
  status: "success" | "failed" | "pending" | string;
}

interface LiveThinkingPanelProps {
  liveTrace?: AgentTraceItem[] | null;
  liveReasoningSteps?: ThoughtStep[] | null;
  isStreaming: boolean;
  currentStage?: string | null;
  finalTrace: (Partial<ResponseTrace> & { agent_trace?: AgentTraceItem[] }) | null;
}

function getStepIcon(type?: string, name?: string) {
  const s = `${type || ""} ${name || ""}`.toLowerCase();
  const cls = "w-3.5 h-3.5 shrink-0";

  if (s.includes("repair") || s.includes("hiệu chỉnh") || s.includes("sửa")) {
    return <RefreshCw className={cn(cls, "text-amber-500")} />;
  }
  if (s.includes("search") || s.includes("retrieval") || s.includes("corpus") || s.includes("web") || s.includes("tra cứu") || s.includes("retrieve")) {
    return <Search className={cn(cls, "text-sky-500")} />;
  }
  if (s.includes("timeline") || s.includes("lịch") || s.includes("niên biểu") || s.includes("thời gian")) {
    return <Calendar className={cn(cls, "text-indigo-500")} />;
  }
  if (s.includes("graph") || s.includes("quan hệ") || s.includes("thực thể")) {
    return <GitCommit className={cn(cls, "text-emerald-500")} />;
  }
  if (s.includes("verify") || s.includes("kiểm chứng") || s.includes("nli") || s.includes("gate") || s.includes("bằng chứng") || s.includes("grade")) {
    return <ShieldCheck className={cn(cls, "text-teal-500")} />;
  }
  if (s.includes("observation") || s.includes("thu nhận") || s.includes("kết quả")) {
    return <FileText className={cn(cls, "text-emerald-500")} />;
  }
  if (s.includes("reasoning") || s.includes("suy luận") || s.includes("phân tích") || s.includes("thought") || s.includes("compose")) {
    return <Brain className={cn(cls, "text-coral")} />;
  }
  if (s.includes("route") || s.includes("gateway") || s.includes("phân loại") || s.includes("classify")) {
    return <GitCommit className={cn(cls, "text-amber-600")} />;
  }
  return <Sparkles className={cn(cls, "text-coral")} />;
}

function ElapsedTimer({ isRunning, startTime }: { isRunning: boolean; startTime?: number }) {
  const [elapsed, setElapsed] = useState(0);
  const startRef = useRef(startTime || Date.now());

  useEffect(() => {
    if (startTime) {
      startRef.current = startTime;
    }
  }, [startTime]);

  useEffect(() => {
    if (!isRunning) return;
    const timer = setInterval(() => {
      setElapsed(Date.now() - startRef.current);
    }, 100);
    return () => clearInterval(timer);
  }, [isRunning]);

  return <span>{(elapsed / 1000).toFixed(1)}s</span>;
}

export const LiveThinkingPanel = memo(function LiveThinkingPanel({
  liveTrace,
  liveReasoningSteps,
  isStreaming,
  currentStage,
  finalTrace,
}: LiveThinkingPanelProps) {
  // Luôn tự động mở rộng (isExpanded = true) khi đang suy nghĩ (streaming)
  // để người dùng theo dõi tiến trình an toàn của tác vụ.
  const [isExpanded, setIsExpanded] = useState(isStreaming);
  const [copied, setCopied] = useState(false);
  const [liveElapsedMs, setLiveElapsedMs] = useState(0);
  const liveStartTimeRef = useRef(Date.now());

  useEffect(() => {
    if (isStreaming) {
      setIsExpanded(true);
      liveStartTimeRef.current = Date.now();
      const interval = setInterval(() => {
        setLiveElapsedMs(Date.now() - liveStartTimeRef.current);
      }, 100);
      return () => clearInterval(interval);
    }
  }, [isStreaming]);

  const richSteps: ThoughtStep[] =
    liveReasoningSteps && liveReasoningSteps.length > 0
      ? liveReasoningSteps
      : finalTrace?.reasoning_steps || [];

  const legacySteps: AgentTraceItem[] =
    liveTrace && liveTrace.length > 0
      ? liveTrace
      : finalTrace?.agent_trace || [];

  const hasRichSteps = richSteps.length > 0;
  const hasLegacySteps = legacySteps.length > 0;
  const hasSteps = hasRichSteps || hasLegacySteps;

  const totalMs = finalTrace?.total_ms || finalTrace?.elapsed_ms || liveElapsedMs || 0;
  const isLive = isStreaming;

  const handleCopyReasoning = useCallback((e: React.MouseEvent) => {
    e.stopPropagation();
    let textToCopy = "";

    if (hasRichSteps) {
      textToCopy = richSteps
        .map((s, idx) => {
          let str = `[${idx + 1}] ${s.title}\n`;
          if (s.content) str += `${s.content}\n`;
          if (s.tool) str += `Công cụ: ${s.tool}\n`;
          if (s.summary) str += `Kết quả: ${s.summary}\n`;
          return str;
        })
        .join("\n");
    } else if (hasLegacySteps) {
      textToCopy = legacySteps
        .map((s, idx) => `[${idx + 1}] ${s.agent}: ${s.action}`)
        .join("\n");
    }

    if (finalTrace?.verification_result) {
      const v = finalTrace.verification_result;
      textToCopy += `\n[Kiểm chứng NLI]: ${v.supported_claims || 0}/${v.total_claims || 0} mệnh đề đạt chuẩn (${Math.round((v.claim_support_rate || 1) * 100)}%)`;
    }

    if (textToCopy) {
      navigator.clipboard.writeText(textToCopy.trim());
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  }, [hasRichSteps, richSteps, hasLegacySteps, legacySteps, finalTrace]);

  // If not streaming and no steps to show, render nothing
  if (!isLive && !hasSteps) {
    return null;
  }

  const stepCount = hasRichSteps ? richSteps.length : legacySteps.length;
  const elapsedFormatted = totalMs > 0 ? (totalMs / 1000).toFixed(1) : "0.0";

  const getStageLabel = () => {
    if (!currentStage) return "Đang suy nghĩ...";
    switch (currentStage) {
      case "classifying":
        return "Đang phân tích câu hỏi...";
      case "retrieving":
        return "Đang tra cứu tư liệu...";
      case "verifying":
        return "Đang kiểm chứng tính chân thực...";
      case "generating":
        return "Đang tổng hợp câu trả lời...";
      default:
        return `Đang xử lý (${currentStage})...`;
    }
  };

  return (
    <div className="mb-2.5 font-sans select-none text-[13px]">
      {/* ─── Ultra-Sleek Trigger Line (DeepSeek-R1 / Claude 3.7 Style) ──────── */}
      <div className="inline-flex items-center gap-1.5 group">
        <button
          type="button"
          onClick={() => setIsExpanded(!isExpanded)}
          className={cn(
            "inline-flex items-center gap-2 py-1 px-2.5 -ml-1 rounded-lg transition-all duration-200 cursor-pointer",
            isLive
              ? "text-coral bg-coral/8 hover:bg-coral/12 font-medium"
              : "text-muted hover:text-ink hover:bg-surface-soft font-normal"
          )}
          aria-expanded={isExpanded}
        >
          {isLive ? (
            <>
              <Brain className="w-3.5 h-3.5 text-coral animate-pulse-slow shrink-0" />
              <span className="text-[12.5px] font-medium tracking-tight">
                {getStageLabel()}
              </span>
              <span className="font-mono text-[11px] opacity-80 tabular-nums">
                (<ElapsedTimer isRunning={isLive} />)
              </span>
            </>
          ) : (
            <>
              <Brain className="w-3.5 h-3.5 text-muted group-hover:text-coral transition-colors" />
              <span className="text-[12.5px] tracking-tight">
                {isExpanded
                  ? "Thu gọn tiến trình"
                  : `Đã xử lý trong ${elapsedFormatted}s`}
              </span>
              {stepCount > 0 && !isExpanded && (
                <span className="text-muted/60 text-[11.5px]">
                  ({stepCount} bước)
                </span>
              )}
              <ChevronDown
                className={cn(
                  "w-3.5 h-3.5 text-muted transition-transform duration-200",
                  isExpanded && "rotate-180 text-ink"
                )}
              />
            </>
          )}
        </button>

        {/* Copy button (Only on hover or when expanded) */}
        {!isLive && hasSteps && isExpanded && (
          <button
            type="button"
            onClick={handleCopyReasoning}
            className="p-1 text-muted/70 hover:text-ink hover:bg-surface-soft rounded-md transition-colors"
            title="Sao chép tiến trình xử lý"
            aria-label="Sao chép tiến trình"
          >
            {copied ? (
              <Check className="w-3 h-3 text-emerald-600" />
            ) : (
              <Copy className="w-3 h-3" />
            )}
          </button>
        )}
      </div>

      {/* ─── Reasoning Content Block (Render only when has content & expanded) ─── */}
      {isExpanded && hasSteps && (
        <div className="mt-2 pl-3.5 ml-1.5 border-l-2 border-hairline hover:border-coral/40 transition-colors space-y-2 text-[12px] text-body/90 leading-relaxed">
          {hasRichSteps ? (
            richSteps.map((step, idx) => (
              <div key={step.id || idx} className="space-y-0.5">
                <div className="flex items-center gap-1.5 font-medium text-ink text-[12px]">
                  {getStepIcon(step.type, step.title || step.tool)}
                  <span>{step.title}</span>
                  {step.tool && (
                    <code className="text-[11px] font-mono text-coral bg-surface-soft px-1.5 py-0.2 rounded border border-hairline/60">
                      {step.tool}
                    </code>
                  )}
                </div>

                {step.content && (
                  <div className="text-body-muted text-[11.5px] pl-4 whitespace-pre-wrap leading-relaxed">
                    {step.content}
                  </div>
                )}

                {step.summary && (
                  <div className="text-emerald-700 dark:text-emerald-400 text-[11.5px] pl-4 flex items-center gap-1">
                    <CheckCircle2 className="w-3 h-3 text-emerald-600 shrink-0" />
                    <span>{step.summary}</span>
                  </div>
                )}
              </div>
            ))
          ) : (
            legacySteps.map((step, idx) => (
              <div key={idx} className="space-y-0.5 py-0.5">
                <div className="flex items-center gap-2 font-medium text-ink text-[12px]">
                  {getStepIcon(undefined, step.agent || step.action)}
                  <span className="font-semibold text-ink text-[12px]">{step.agent}</span>
                  {step.status === "success" && (
                    <CheckCircle2 className="w-3 h-3 text-emerald-600 shrink-0" />
                  )}
                  {step.status === "failed" && (
                    <AlertCircle className="w-3 h-3 text-rose-500 shrink-0" />
                  )}
                </div>
                {step.action && step.action !== step.agent && (
                  <p className="text-body-muted text-[11.5px] pl-5 leading-relaxed">
                    {step.action}
                  </p>
                )}
              </div>
            ))
          )}

          {/* NLI verification summary if available */}
          {finalTrace?.verification_result && (
            <div className="pt-1.5 flex items-center gap-1.5 text-[11.5px] text-emerald-700 dark:text-emerald-400 font-medium">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
              <span>
                Kiểm chứng NLI: {finalTrace.verification_result.supported_claims ?? 0}/
                {finalTrace.verification_result.total_claims ?? 0} mệnh đề đạt chuẩn (
                {Math.round((finalTrace.verification_result.claim_support_rate ?? 1) * 100)}%)
              </span>
            </div>
          )}
        </div>
      )}
    </div>
  );
});
