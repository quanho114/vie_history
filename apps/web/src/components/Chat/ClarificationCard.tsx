import React, { useState } from "react";
import type { ClarificationQuestion } from "@/types";
import { Sparkles, Check, Compass, Edit3, ArrowRight, CheckCircle2 } from "lucide-react";
import { cn } from "@/lib/utils/cn";

interface ClarificationCardProps {
  questions: ClarificationQuestion[];
  onSubmit: (answers: Record<string, string>) => void;
  disabled?: boolean;
}

export const ClarificationCard: React.FC<ClarificationCardProps> = ({
  questions,
  onSubmit,
  disabled = false,
}) => {
  // Initialize default selected choices based on recommended option
  const [selected, setSelected] = useState<Record<string, string>>(() => {
    const init: Record<string, string> = {};
    questions.forEach((q) => {
      const recIdx = q.recommended ?? 0;
      if (q.options && q.options[recIdx]) {
        init[q.id] = q.options[recIdx].label;
      }
    });
    return init;
  });

  const [customText, setCustomText] = useState<Record<string, string>>({});
  const [isOtherActive, setIsOtherActive] = useState<Record<string, boolean>>({});
  const [submitted, setSubmitted] = useState(false);

  const handleSelectOption = (qId: string, label: string) => {
    if (disabled || submitted) return;
    setIsOtherActive((prev) => ({ ...prev, [qId]: false }));
    setSelected((prev) => ({ ...prev, [qId]: label }));
  };

  const handleSelectOther = (qId: string) => {
    if (disabled || submitted) return;
    setIsOtherActive((prev) => ({ ...prev, [qId]: true }));
    setSelected((prev) => ({ ...prev, [qId]: customText[qId] || "" }));
  };

  const handleCustomTextChange = (qId: string, text: string) => {
    if (disabled || submitted) return;
    setCustomText((prev) => ({ ...prev, [qId]: text }));
    setSelected((prev) => ({ ...prev, [qId]: text }));
  };

  const handleConfirm = () => {
    if (disabled || submitted) return;
    setSubmitted(true);
    onSubmit(selected);
  };

  if (!questions || questions.length === 0) {
    return null;
  }

  return (
    <div className="w-full my-4 rounded-2xl border border-hairline/80 bg-surface-card/70 backdrop-blur-md p-5 shadow-sm transition-all animate-fade-in text-left">
      {/* Header */}
      <div className="flex items-center justify-between gap-2 mb-4 pb-3 border-b border-hairline/60">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-coral/10 text-coral">
            <Compass className="h-4 w-4" />
          </div>
          <div>
            <h4 className="text-[13.5px] font-semibold text-ink leading-tight">
              Định hướng & Trọng tâm tra cứu
            </h4>
            <p className="text-[11.5px] text-muted leading-tight mt-0.5">
              Chủ đề này có nhiều góc độ lịch sử. Vui lòng chọn hướng bạn muốn tìm hiểu sâu:
            </p>
          </div>
        </div>
      </div>

      {/* Questions & Options */}
      <div className="space-y-5">
        {questions.map((q, qIdx) => {
          const otherSelected = isOtherActive[q.id];
          return (
            <div key={q.id || qIdx} className="space-y-2.5">
              {q.question && (
                <p className="text-[13px] font-medium text-body-strong leading-relaxed">
                  {q.question}
                </p>
              )}

              <div className="grid grid-cols-1 gap-2">
                {q.options.map((opt, optIdx) => {
                  const isRecommended = q.recommended === optIdx;
                  const isChecked = selected[q.id] === opt.label && !otherSelected;

                  return (
                    <button
                      key={optIdx}
                      type="button"
                      disabled={disabled || submitted}
                      onClick={() => handleSelectOption(q.id, opt.label)}
                      className={cn(
                        "group relative flex w-full items-start justify-between gap-3 p-3.5 rounded-xl border text-left transition-all duration-150 cursor-pointer",
                        isChecked
                          ? "border-coral/60 bg-surface-input shadow-sm ring-1 ring-coral/20"
                          : "border-hairline/60 bg-surface-soft/40 hover:bg-surface-input hover:border-hairline hover:shadow-2xs",
                        (disabled || submitted) && "opacity-75 cursor-default pointer-events-none"
                      )}
                    >
                      <div className="flex items-start gap-3 min-w-0 flex-1">
                        {/* Radio Checkmark Circle */}
                        <div
                          className={cn(
                            "flex h-4 w-4 mt-0.5 shrink-0 items-center justify-center rounded-full border transition-all",
                            isChecked
                              ? "border-coral bg-coral text-white"
                              : "border-muted/40 bg-transparent group-hover:border-muted"
                          )}
                        >
                          {isChecked && <Check className="h-2.5 w-2.5 stroke-[3]" />}
                        </div>

                        {/* Text details */}
                        <div className="flex-1 min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <span
                              className={cn(
                                "text-[13px] leading-snug",
                                isChecked
                                  ? "font-semibold text-ink"
                                  : "font-normal text-body group-hover:text-ink"
                              )}
                            >
                              {opt.label}
                            </span>
                            {isRecommended && (
                              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-medium bg-coral/10 text-coral border border-coral/20">
                                <Sparkles className="h-2.5 w-2.5" />
                                Đề xuất
                              </span>
                            )}
                          </div>
                          {opt.description && (
                            <p className="text-[12px] text-muted leading-relaxed mt-1">
                              {opt.description}
                            </p>
                          )}
                        </div>
                      </div>
                    </button>
                  );
                })}

                {/* Custom input / Khác */}
                <div
                  className={cn(
                    "rounded-xl border p-3.5 transition-all",
                    otherSelected
                      ? "border-coral/60 bg-surface-input shadow-sm ring-1 ring-coral/20"
                      : "border-hairline/60 bg-surface-soft/40 hover:bg-surface-input hover:border-hairline"
                  )}
                >
                  <button
                    type="button"
                    onClick={() => handleSelectOther(q.id)}
                    className="flex w-full items-center gap-2.5 text-left border-0 bg-transparent cursor-pointer p-0"
                  >
                    <div
                      className={cn(
                        "flex h-4 w-4 shrink-0 items-center justify-center rounded-full border transition-all",
                        otherSelected
                          ? "border-coral bg-coral text-white"
                          : "border-muted/40 bg-transparent"
                      )}
                    >
                      {otherSelected && <Check className="h-2.5 w-2.5 stroke-[3]" />}
                    </div>
                    <span
                      className={cn(
                        "text-[12.5px] flex items-center gap-1.5",
                        otherSelected ? "font-semibold text-ink" : "text-muted hover:text-ink font-medium"
                      )}
                    >
                      <Edit3 className="h-3.5 w-3.5" />
                      Tùy chọn khác (Nhập yêu cầu riêng của bạn)
                    </span>
                  </button>

                  {otherSelected && (
                    <div className="mt-3 pt-2.5 border-t border-hairline/40 animate-fade-in">
                      <input
                        type="text"
                        disabled={disabled || submitted}
                        placeholder="Ví dụ: Chỉ tìm hiểu về kế cắm cọc và địa hình cửa sông..."
                        value={customText[q.id] || ""}
                        onChange={(e) => handleCustomTextChange(q.id, e.target.value)}
                        className="w-full text-[12.5px] px-3 py-2 rounded-lg border border-hairline bg-surface-input text-ink placeholder:text-soft focus:outline-none focus:border-coral/70 focus:ring-1 focus:ring-coral/30"
                        autoFocus
                      />
                    </div>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {/* Action Footer */}
      <div className="mt-5 pt-3 border-t border-hairline/60 flex items-center justify-end">
        <button
          type="button"
          disabled={disabled || submitted}
          onClick={handleConfirm}
          className={cn(
            "flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl text-[13px] font-semibold text-white transition-all shadow-xs",
            submitted
              ? "bg-muted cursor-not-allowed opacity-80"
              : "bg-coral hover:bg-coral-hover active:scale-[0.98] cursor-pointer"
          )}
        >
          {submitted ? (
            <>
              <CheckCircle2 className="h-4 w-4 animate-scale-up" />
              <span>Đang phân tích theo lựa chọn...</span>
            </>
          ) : (
            <>
              <span>Xác nhận & Tiếp tục</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </>
          )}
        </button>
      </div>
    </div>
  );
};

