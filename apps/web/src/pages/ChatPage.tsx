import { useState, useRef, useEffect, memo, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { useChatStore } from "@/stores/chatStore";
import { useUIStore } from "@/stores/uiStore";
import { useAuthStore } from "@/stores/authStore";
import { cn } from "@/lib/utils/cn";
import { Send, Paperclip, Search, Copy, ThumbsUp, ThumbsDown, RefreshCw, Share2, Square, Check, Key, Settings, ChevronDown, Sliders, ChevronRight, AlertCircle, Bot, Sparkles, BookOpen, Compass, Milestone } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Message, Citation, RoutingContext } from "@/types";
import { LiveThinkingPanel } from "@/components/Chat/LiveThinkingPanel";
import { PROVINCES_DATA } from "@/components/UI/VietnamMap";
import { normalizeMarkdownTables } from "@/lib/utils/markdown";
import { ClarificationCard } from "@/components/Chat/ClarificationCard";

/* ========================================
   Spike-mark SVG Logo
   ======================================== */

function SpikeMarkLogo({ size = 40 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 100 100"
      fill="#cc785c"
      aria-hidden="true"
    >
      {/* Central Star - Shining Gold at the heart of the Lotus */}
      <polygon points="50,42 52.5,50 60,50 54,55 56,62 50,58 44,62 46,55 40,50 47.5,50" fill="#f5c542" />
      {/* Central Petal */}
      <path d="M 50 15 C 44 32, 44 65, 50 82 C 56 65, 56 32, 50 15 Z" fill="currentColor" />
      {/* Inner Left Petal */}
      <path d="M 46 82 C 38 65, 28 42, 33 26 C 39 23, 44 48, 46 82 Z" fill="currentColor" />
      {/* Inner Right Petal */}
      <path d="M 54 82 C 62 65, 72 42, 67 26 C 61 23, 56 48, 54 82 Z" fill="currentColor" />
      {/* Outer Left Petal */}
      <path d="M 42 82 C 26 70, 10 52, 16 35 C 24 30, 34 55, 42 82 Z" fill="currentColor" />
      {/* Outer Right Petal */}
      <path d="M 58 82 C 74 70, 90 52, 84 35 C 76 30, 66 55, 58 82 Z" fill="currentColor" />
      {/* Supporting Bottom Leaves */}
      <path d="M 40 84 C 20 88, 12 88, 6 82 C 14 74, 30 74, 40 84 Z" fill="currentColor" opacity="0.8" />
      <path d="M 60 84 C 80 88, 88 88, 94 82 C 86 74, 70 74, 60 84 Z" fill="currentColor" opacity="0.8" />
    </svg>
  );
}

/* ========================================
   AI Avatar Icon
   ======================================== */

function AIAvatar({ size = 26 }: { size?: number }) {
  return (
    <div
      className="rounded-full flex items-center justify-center flex-shrink-0"
      style={{ width: size, height: size, backgroundColor: "var(--surface-card)" }}
    >
      <svg
        width={Math.round(size * 0.5)}
        height={Math.round(size * 0.5)}
        viewBox="0 0 13 13"
        fill="none"
        aria-hidden="true"
      >
        <path
          d="M6.5 1v11M1 6.5h11M2.3 2.3l8.4 8.4M10.7 2.3L2.3 10.7"
          stroke="var(--coral)"
          strokeWidth="1.4"
          strokeLinecap="round"
        />
      </svg>
    </div>
  );
}

/* ========================================
   Typing Indicator Dots
   ======================================== */

function TypingDots() {
  return (
    <div className="flex items-center gap-1">
      {[0, 150, 300].map((delay) => (
        <span
          key={delay}
          style={{
            width: 6,
            height: 6,
            borderRadius: "50%",
            backgroundColor: "var(--muted)",
            display: "inline-block",
            animation: `typing-dot 1.2s ease-in-out ${delay}ms infinite`,
          }}
        />
      ))}
    </div>
  );
}

/* ========================================
   Message Action Buttons
   ======================================== */

interface MessageActionsProps {
  message: Message;
  onRegenerate?: () => void;
  showSources?: boolean;
  onToggleSources?: () => void;
  hasCitations?: boolean;
}

function MessageActions({
  message,
  onRegenerate,
  showSources,
  onToggleSources,
  hasCitations,
}: MessageActionsProps) {
  const [copied, setCopied] = useState(false);
  const [vote, setVote] = useState<"like" | "dislike" | null>(null);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(message.content || "");
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch (err) {
      console.error("Failed to copy:", err);
    }
  };

  const showToast = useUIStore((s) => s.showToast);

  const handleShare = async () => {
    try {
      if (navigator.share) {
        await navigator.share({
          title: "HistoriAI Answer",
          text: message.content || "",
        });
      } else {
        await navigator.clipboard.writeText(window.location.href);
        showToast("Đã sao chép liên kết cuộc trò chuyện vào bộ nhớ tạm!", "success");
      }
    } catch (err) {
      console.error("Failed to share:", err);
    }
  };

  return (
    <div className="flex items-center gap-1">
      <button
        onClick={handleCopy}
        className="p-1.5 rounded-md transition-colors hover:bg-surface-soft"
        title="Sao chép"
        style={{ background: "none", border: "none", cursor: "pointer", color: copied ? "var(--success)" : "var(--soft)" }}
      >
        {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
      </button>
      <button
        onClick={() => setVote(vote === "like" ? null : "like")}
        className="p-1.5 rounded-md transition-colors hover:bg-surface-soft"
        title="Thích"
        style={{
          background: "none",
          border: "none",
          cursor: "pointer",
          color: vote === "like" ? "var(--coral)" : "var(--soft)",
        }}
      >
        <ThumbsUp className="w-3.5 h-3.5" fill={vote === "like" ? "var(--coral)" : "none"} />
      </button>
      <button
        onClick={() => setVote(vote === "dislike" ? null : "dislike")}
        className="p-1.5 rounded-md transition-colors hover:bg-surface-soft"
        title="Không thích"
        style={{
          background: "none",
          border: "none",
          cursor: "pointer",
          color: vote === "dislike" ? "var(--coral)" : "var(--soft)",
        }}
      >
        <ThumbsDown className="w-3.5 h-3.5" fill={vote === "dislike" ? "var(--coral)" : "none"} />
      </button>
      {onRegenerate && (
        <button
          onClick={onRegenerate}
          className="p-1.5 rounded-md transition-colors hover:bg-surface-soft"
          title="Tái tạo"
          style={{ background: "none", border: "none", cursor: "pointer", color: "var(--soft)" }}
        >
          <RefreshCw className="w-3.5 h-3.5" />
        </button>
      )}
      <button
        onClick={handleShare}
        className="p-1.5 rounded-md transition-colors hover:bg-surface-soft"
        title="Chia sẻ"
        style={{ background: "none", border: "none", cursor: "pointer", color: "var(--soft)" }}
      >
        <Share2 className="w-3.5 h-3.5" />
      </button>
    </div>
  );
}

function formatCitationTitle(title: string) {
  if (!title) return "Tài liệu";
  if (title.startsWith("http://") || title.startsWith("https://")) {
    try {
      const url = new URL(title);
      const domain = url.hostname.replace("www.", "");
      const path = decodeURIComponent(url.pathname);
      if (path && path !== "/") {
        const lastPart = path.split("/").pop();
        if (lastPart) {
          return `${domain} › ${lastPart.replace(/_/g, " ")}`;
        }
      }
      return domain;
    } catch {
      return title;
    }
  }
  return title;
}

function CitationCard({ citation, index, messageId }: { citation: Citation; index: number; messageId?: string }) {
  let domain = "";
  let faviconUrl = "";

  // 1. Try to extract Wikipedia article name from URL if possible
  let wikiTitle = "";
  if (citation.source_url && citation.source_url.includes("wikipedia.org/wiki/")) {
    try {
      const url = new URL(citation.source_url);
      const pathParts = url.pathname.split("/wiki/")[1];
      if (pathParts) {
        wikiTitle = decodeURIComponent(pathParts).replace(/_/g, " ");
      }
    } catch {
      // Fallback
    }
  }

  // 2. Determine base title: prioritize Wikipedia extracted title -> document_title -> section_title
  const pageTitle = wikiTitle || citation.document_title || citation.section_title || "Tài liệu tham khảo";
  
  // 3. Create full tooltip showing both document title and section title if available
  const tooltipText = (() => {
    const doc = citation.document_title || wikiTitle;
    const sec = citation.section_title;
    if (doc && sec && doc !== sec) {
      return `${doc} › ${sec}`;
    }
    return pageTitle;
  })();

  if (citation.source_url && (citation.source_url.startsWith("http://") || citation.source_url.startsWith("https://"))) {
    try {
      const url = new URL(citation.source_url);
      domain = url.hostname.replace("www.", "");
      faviconUrl = `https://www.google.com/s2/favicons?domain=${url.hostname}&sz=16`;
    } catch {
      domain = "Tài liệu";
    }
  } else {
    domain = "Cơ sở dữ liệu";
  }

  // Shorten pageTitle if it looks like a URL path
  const displayTitle = (() => {
    if (pageTitle.startsWith("http")) {
      try {
        const u = new URL(pageTitle);
        const parts = u.pathname.split("/").filter(Boolean);
        return parts.length > 0 ? decodeURIComponent(parts[parts.length - 1]).replace(/_/g, " ") : u.hostname;
      } catch { return pageTitle; }
    }
    return pageTitle.length > 36 ? pageTitle.slice(0, 36) + "…" : pageTitle;
  })();

  return (
    <a
      id={messageId ? `cite-${messageId}-${index}` : `cite-${index}`}
      href={citation.source_url || "#"}
      target="_blank"
      rel="noopener noreferrer"
      title={tooltipText}
      className="citation-card inline-flex items-center gap-1.5 group"
      style={{
        padding: "4px 10px 4px 6px",
        borderRadius: 20,
        textDecoration: "none",
        maxWidth: 280,
      }}
    >
      {/* Index badge */}
      <span className="citation-badge" style={{ width: 17, height: 17, fontSize: 9.5 }}>
        {index}
      </span>

      {/* Favicon */}
      {faviconUrl && (
        <img
          src={faviconUrl}
          alt=""
          width={12} height={12}
          className="flex-shrink-0 opacity-70"
          onError={e => { (e.target as HTMLImageElement).style.display = "none"; }}
        />
      )}

      {/* Title */}
      <span
        className="truncate group-hover:text-coral transition-colors"
        style={{ fontSize: 11.5, fontWeight: 500, color: "var(--body-strong)", lineHeight: 1.3 }}
      >
        {displayTitle}
      </span>
    </a>
  );
}

/* ========================================
   Code Block
   ======================================== */

interface CodeBlockProps {
  code: string;
  language?: string;
}

function CodeBlock({ code, language }: CodeBlockProps) {
  const lines = code.split("\n");

  return (
    <div className="my-4">
      <div
        className="flex items-center justify-between mb-3"
        style={{
          backgroundColor: "var(--surface-dark-el)",
          borderRadius: "var(--r-lg) var(--r-lg) 0 0",
          padding: "8px 12px",
        }}
      >
        <span
          className="text-[11px] uppercase tracking-wider"
          style={{ color: "var(--on-dark-soft)" }}
        >
          {language || "code"}
        </span>
        <button
          className="p-1 rounded transition-colors"
          style={{ background: "none", border: "none", cursor: "pointer", color: "var(--on-dark-soft)" }}
          title="Sao chép mã"
          aria-label="Sao chép mã"
        >
          <Copy className="w-3.5 h-3.5" />
        </button>
      </div>
      <pre
        className="overflow-x-auto"
        style={{
          backgroundColor: "var(--surface-dark)",
          borderRadius: "0 0 var(--r-lg) var(--r-lg)",
          padding: "12px",
          margin: 0,
        }}
      >
        <code>
          {lines.map((line, i) => (
            <div key={i} className="flex">
              <span
                className="select-none pr-4 text-right"
                style={{ userSelect: "none", minWidth: "2rem", color: "var(--on-dark-soft)" }}
              >
                {i + 1}
              </span>
              <span style={{ color: "var(--on-dark)" }}>{line}</span>
            </div>
          ))}
        </code>
      </pre>
    </div>
  );
}

/* ========================================
   Tag Component
   ======================================== */

function Tag({
  children,
  onClick,
}: {
  children: React.ReactNode;
  onClick?: () => void;
}) {
  return (
    <button
      onClick={onClick}
      className="tag"
      style={onClick ? { cursor: "pointer" } : { cursor: "default" }}
    >
      {children}
    </button>
  );
}

/* ========================================
   Empty State
   ======================================== */

function WelcomeGreeting() {
  const user = useAuthStore((s) => s.user);
  return (
    <div className="flex flex-col items-center justify-center w-full text-center space-y-6 animate-fade-in">
      {/* Title */}
      <div className="space-y-3">
        <h2
          className="font-serif tracking-tight text-ink"
          style={{
            fontFamily: "var(--font-display)",
            fontSize: "clamp(2.5rem, 5vw, 3.5rem)",
            fontWeight: 400,
            lineHeight: 1.15,
          }}
        >
          Chào <span className="text-coral font-medium">{user?.username || "bạn nghiên cứu"}</span>,
        </h2>
        <p
          className="font-sans font-light tracking-wide text-muted max-w-[540px] mx-auto"
          style={{
            fontSize: "clamp(16px, 3.5vw, 18.5px)",
            lineHeight: 1.6,
          }}
        >
          Tôi là trợ lý ảo <span className="font-medium text-body-strong">HistoriAI</span>. Hôm nay bạn muốn tìm hiểu sự kiện lịch sử nào?
        </p>
      </div>
    </div>
  );
}

function WelcomeSuggestions({ onSuggestion }: { onSuggestion: (text: string) => void }) {
  const suggestions = [
    {
      text: "Diễn biến chính chiến dịch Điện Biên Phủ 1954",
      tag: "Chiến dịch",
      icon: Compass,
    },
    {
      text: "Sự kiện Lý Công Uẩn dời đô về Thăng Long 1010",
      tag: "Dời đô",
      icon: Milestone,
    },
    {
      text: "Nội dung cốt lõi của Hiệp định Giơ-né-vơ 1954",
      tag: "Hiệp định",
      icon: BookOpen,
    }
  ];

  return (
    <div className="w-full space-y-8 animate-fade-in pt-4">
      {/* Suggestions Grid */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5 w-full">
        {suggestions.map((item, idx) => {
          const Icon = item.icon;
          return (
            <button
              key={idx}
              onClick={() => onSuggestion(item.text)}
              className="group relative flex flex-col justify-between p-6 text-left transition-all duration-300 bg-gradient-to-br from-surface-input/90 to-canvas/90 dark:from-surface-strong/90 dark:to-surface-card/90 backdrop-blur-md border border-hairline/60 rounded-2xl hover:border-coral/40 hover:shadow-[0_12px_30px_rgba(204,120,92,0.06)] hover:-translate-y-1 hover:scale-[1.01] h-40 cursor-pointer overflow-hidden shadow-sm"
            >
              {/* Subtle top light reflection glow effect */}
              <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-coral/20 to-transparent opacity-0 group-hover:opacity-100 transition-opacity duration-300" />

              {/* Top Row - Badge & Index */}
              <div className="flex items-center justify-between w-full">
                <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-surface-soft/60 border border-hairline/40">
                  <Icon size={12} className="text-coral" />
                  <span className="text-[10px] font-mono tracking-wider text-muted uppercase font-medium">
                    {item.tag}
                  </span>
                </div>
                <span className="text-[11px] font-mono text-coral/50 group-hover:text-coral transition-colors font-semibold">
                  0{idx + 1}
                </span>
              </div>

              {/* Bottom Row - Text & Accent Arrow */}
              <div className="flex items-end justify-between w-full mt-4">
                <span className="text-[14.5px] font-sans font-light leading-relaxed text-body group-hover:text-ink transition-colors pr-3">
                  {item.text}
                </span>
                <span className="flex-shrink-0 inline-flex items-center justify-center w-7 h-7 rounded-full bg-surface-soft/80 text-muted border border-hairline/40 group-hover:bg-coral group-hover:text-on-primary group-hover:border-coral transition-all duration-300 shadow-sm">
                  <ChevronRight size={13} className="group-hover:translate-x-0.5 transition-transform" />
                </span>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}

/* ========================================
   Streaming Indicator (Dots)
   ======================================== */

function StreamingIndicator() {
  return (
    <div className="flex gap-3 animate-fade-in">
      <AIAvatar size={26} />
      <div className="flex items-center gap-2" style={{ color: "var(--muted)", paddingTop: 5 }}>
        <TypingDots />
      </div>
    </div>
  );
}

const STAGE_LABELS: Record<string, string> = {
  classifying: "Phân loại câu hỏi",
  retrieving: "Tìm nguồn",
  verifying: "Kiểm chứng",
  generating: "Soạn câu trả lời",
};

function StageIndicator({ stage }: { stage: string | null }) {
  if (!stage) return null;
  return (
    <span className="text-[12px]" style={{ color: "var(--soft)" }}>
      {STAGE_LABELS[stage] || stage}
    </span>
  );
}

/* ========================================
   Message Row
   ======================================== */

function formatCitationsInText(
  content: string,
  citations: Citation[] | undefined,
  citationMap: Record<number, number>
) {
  if (!content) return "";

  // Remove standalone citation lines like a line that is just "[2]" or "[S2]" with nothing else
  // These are LLM artifacts where citations appear on their own line
  let cleaned = content.replace(/^\s*\[S?\d+\]\s*$/gm, "");
  // Collapse multiple blank lines into one
  cleaned = cleaned.replace(/\n{3,}/g, "\n\n");

  if (!citations || citations.length === 0) return cleaned;

  // Replace [S1] or [1] with superscript anchor links to citation cards at bottom
  return cleaned.replace(/\[S?(\d+)\]/g, (match, numStr) => {
    const num = parseInt(numStr, 10);
    const originalIndex = num - 1;
    if (originalIndex >= 0 && originalIndex < citations.length) {
      const uniqueNum = citationMap[originalIndex] || num;
      // Use internal anchor - avoid showing full encoded URLs in the text
      return `[${uniqueNum}](#cite-${uniqueNum})`;
    }
    return match;
  });
}

function MessageRow({
  message,
  isStreaming,
  isLatestMessage = false,
  onRegenerate,
  liveTrace,
  liveReasoningSteps,
  currentStage,
}: {
  message: Message;
  isStreaming?: boolean;
  isLatestMessage?: boolean;
  onRegenerate?: () => void;
  liveTrace?: Array<{ agent: string; action: string; status: string }> | null;
  liveReasoningSteps?: ThoughtStep[] | null;
  currentStage?: string | null;
}) {
  const isUser = message.role === "user";

  // Pre-calculate deduplicated citations and generate a mapping from
  // original indexes in the text to deduplicated display indexes.
  const citations = message.citations || [];
  const seen = new Set<string>();
  const uniqueCitations: Citation[] = [];
  const citationMap: Record<number, number> = {}; // originalIndex -> 1-based uniqueIndex

  citations.forEach((c, idx) => {
    const key = c.source_url || c.document_title || Math.random().toString();
    if (!seen.has(key)) {
      seen.add(key);
      uniqueCitations.push(c);
    }
    const uniqueIdx = uniqueCitations.findIndex(
      (uc) => uc.source_url === c.source_url && uc.document_title === c.document_title
    );
    citationMap[idx] = uniqueIdx + 1;
  });

  return (
    <div
      className={cn("msg-row flex gap-3 animate-fade-in w-full")}
      style={{
        justifyContent: isUser ? "flex-end" : "flex-start",
      }}
    >
      {/* Avatar for AI */}
      {!isUser && <AIAvatar size={26} />}

      {/* Content */}
      <div
        className={cn("flex flex-col gap-2", isUser ? "max-w-[70%]" : "flex-1 w-full max-w-none")}
        style={{
          alignItems: isUser ? "flex-end" : "flex-start",
        }}
      >
        {/* Live Thinking Panel — shown ABOVE content, visible during streaming */}
        {!isUser && (
          <LiveThinkingPanel
            liveTrace={isStreaming ? (liveTrace || null) : null}
            liveReasoningSteps={isStreaming ? (liveReasoningSteps || null) : null}
            isStreaming={!!isStreaming}
            currentStage={currentStage}
            finalTrace={message.trace}
          />
        )}

        {/* Bubble */}
        <div
          className={isUser ? "bubble-user w-fit" : "bubble-ai w-full"}
          style={isUser ? {
            width: "fit-content",
            wordBreak: "normal",
            overflowWrap: "break-word",
            whiteSpace: "pre-wrap"
          } : (!message.content && !isStreaming && message.clarification ? { padding: 0, backgroundColor: "transparent", border: "none", boxShadow: "none" } : undefined)}
        >
          {/* AI message with markdown + cursor */}
          {!isUser && (message.content || isStreaming) && (
            <div className="prose prose-sm max-w-none w-full markdown-content">
              <ReactMarkdown
                remarkPlugins={[remarkGfm]}
                components={{
                  code({ className, children, ...props }) {
                    const match = /language-(\w+)/.exec(className || "");
                    const isInline = !match;
                    return isInline ? (
                      <code
                        className="px-1.5 py-0.5 rounded text-[13px]"
                        style={{
                          backgroundColor: "var(--surface-soft)",
                          fontFamily: "var(--font-mono)",
                        }}
                        {...props}
                      >
                        {children}
                      </code>
                    ) : (
                      <CodeBlock code={String(children)} language={match?.[1]} />
                    );
                  },
                  a({ href, children }) {
                    const childText = Array.isArray(children) ? children[0] : children;
                    const isCitation = typeof childText === "string" && /^\d+$/.test(childText) && href?.startsWith("#cite-");
                    if (isCitation) {
                      const num = parseInt(childText, 10);
                      const uniqueIdx = num - 1;
                      const citation = uniqueCitations[uniqueIdx];

                      // Resolve actual source or document link to open in new tab
                      let destUrl = "";
                      if (citation) {
                        if (citation.source_url && (citation.source_url.startsWith("http://") || citation.source_url.startsWith("https://"))) {
                          destUrl = citation.source_url;
                        } else if (citation.document_id) {
                          destUrl = `/documents/${citation.document_id}`;
                        }
                      }

                      return (
                        <a
                          href={destUrl || href}
                          target="_blank"
                          rel="noopener noreferrer"
                          style={{
                            color: "var(--coral)",
                            fontWeight: "700",
                            fontSize: "10px",
                            marginLeft: "1px",
                            marginRight: "1px",
                            cursor: "pointer",
                            textDecoration: "none",
                            display: "inline-block",
                            verticalAlign: "super",
                          }}
                          title={citation ? (citation.section_title || citation.document_title || "Mở tài liệu gốc") : `Nguồn [${childText}]`}
                          onClick={(e) => {
                            // If we have a direct external URL or document detail page, open it directly in a new tab
                            if (destUrl) {
                              // Standard default behavior for target="_blank" is fine, let it open new tab
                              return;
                            }
                            
                            // Fallback: If no direct URL, smoothly scroll to card at bottom (scoped to this message)
                            e.preventDefault();
                            const targetId = `cite-${message.id}-${childText}`;
                            const element = document.getElementById(targetId);
                            if (element) {
                              element.scrollIntoView({ behavior: "smooth", block: "center" });
                              element.style.borderColor = "var(--coral)";
                              element.style.backgroundColor = "rgba(204,120,92,0.18)";
                              element.style.boxShadow = "0 0 12px rgba(204,120,92,0.5)";
                              element.style.transform = "scale(1.05)";
                              setTimeout(() => {
                                element.style.borderColor = "";
                                element.style.backgroundColor = "";
                                element.style.boxShadow = "";
                                element.style.transform = "";
                              }, 1800);
                            }
                          }}
                        >
                          [{childText}]
                        </a>
                      );
                    }
                    return (
                      <a
                        href={href}
                        target="_blank"
                        rel="noopener noreferrer"
                        style={{ color: "var(--coral)" }}
                      >
                        {children}
                      </a>
                    );
                  },
                  table: ({ children }) => (
                    <div className="overflow-x-auto my-4 max-w-full rounded-xl border border-hairline select-text">
                      <table className="min-w-full font-serif text-body-sm text-body-strong border-t-2 border-b-2 border-ink/60 border-collapse">
                        {children}
                      </table>
                    </div>
                  ),
                  thead: ({ children }) => <thead className="border-b border-ink/40 bg-surface-soft/50">{children}</thead>,
                  th: ({ children }) => <th className="py-2 px-3 font-bold text-ink text-left">{children}</th>,
                  td: ({ children }) => <td className="py-2 px-3 border-b border-hairline-soft">{children}</td>,
                }}
              >
                {normalizeMarkdownTables(formatCitationsInText(message.content || "", message.citations, citationMap))}
              </ReactMarkdown>
              {/* Streaming cursor */}
              {isStreaming && (
                <span
                  className="inline-block w-2.5 h-2.5 rounded-full ml-1"
                  style={{
                    backgroundColor: "var(--coral)",
                    verticalAlign: "middle",
                    boxShadow: "0 0 8px var(--coral)",
                    animation: "cursor-pulse 1.2s ease-in-out infinite",
                  }}
                />
              )}
            </div>
          )}
          {/* Interactive Clarification Card (Hiển thị cho tin nhắn cuối cùng hoặc tin nhắn chưa có câu trả lời tiếp theo) */}
          {!isUser &&
            message.clarification &&
            message.clarification.questions &&
            message.clarification.questions.length > 0 && (
              <div className="mt-2">
                <ClarificationCard
                  questions={message.clarification.questions}
                  onSubmit={(answers) => {
                    const text = Object.values(answers).filter(Boolean).join("; ");
                    const question = message.clarification?.questions[0];
                    const selectedLabel = question ? answers[question.id] : undefined;
                    const selectedOption = question?.options.find((option) => option.label === selectedLabel);
                    const routingContext: RoutingContext | undefined =
                      message.clarification?.family_id && selectedOption?.id
                        ? {
                            family_id: message.clarification.family_id,
                            candidate_id: selectedOption.id,
                            source_message_id: message.id,
                          }
                        : undefined;
                    if (text) {
                      useChatStore.getState().sendMessage(text, undefined, routingContext);
                    }
                  }}
                  disabled={isStreaming || !isLatestMessage}
                />
              </div>
            )}


          {/* User message plain text */}
          {isUser && message.content}

          {/* Actions hiện khi hover */}
          {!isUser && !isStreaming && message.content && (
            <div className="mt-2 flex items-center gap-2">
              <MessageActions
                message={message}
                onRegenerate={onRegenerate}
                hasCitations={message.citations && message.citations.length > 0}
              />
            </div>
          )}
        </div>

        {/* Citations */}
        {!isUser &&
          uniqueCitations.length > 0 &&
          message.content && (
            <div className="mt-3 pt-3 w-full" style={{ borderTop: "1px solid var(--hairline-soft)" }}>
              <p
                className="mb-2 text-[10px] font-semibold uppercase tracking-widest"
                style={{ color: "var(--muted)" }}
              >
                Nguồn
              </p>
              <div className="flex flex-wrap gap-1.5 animate-fade-in">
                {uniqueCitations.map((citation, i) => (
                  <CitationCard key={i} citation={citation} index={i + 1} messageId={message.id} />
                ))}
              </div>

            </div>
          )}

      </div>
    </div>
  );
}

/* ========================================
   Input Bar
   ======================================== */

const PROVIDERS = [
  { id: "gemini", name: "Gemini", icon: Sparkles, defaultModels: ["gemini-1.5-pro", "gemini-1.5-flash", "gemini-2.0-flash-exp", "gemini-2.0-flash"] },
  { id: "groq", name: "Groq", icon: Bot, defaultModels: ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "gemma2-9b-it", "mixtral-8x7b-32768"] },
  { id: "openai", name: "OpenAI", icon: Bot, defaultModels: ["auto", "gpt-4o", "gpt-4-turbo", "gpt-3.5-turbo"], detectKey: "detected_models_openai" },
  { id: "ollama", name: "Ollama", icon: Settings, defaultModels: ["llama3", "mistral", "phi3"], detectKey: "detected_models_ollama" },
  { id: "9router", name: "9Router", icon: Sliders, defaultModels: ["auto", "gpt-4o", "gemini-2.0-flash", "claude-3-5-sonnet"], detectKey: "detected_models_9router" },
];

interface InputBarProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: (e: React.FormEvent) => void;
  disabled?: boolean;
  placeholder?: string;
  onStop?: () => void;
  stage?: string | null;
  activeProvider: string;
  activeModel: string;
  isKeyMissing?: boolean;
  dropdownPosition?: "top" | "bottom";
}

const InputBar = memo(function InputBar({
  value,
  onChange,
  onSubmit,
  disabled,
  placeholder,
  onStop,
  stage,
  activeProvider,
  activeModel,
  isKeyMissing,
  dropdownPosition = "top",
}: InputBarProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const dropdownRef = useRef<HTMLDivElement>(null);
  const modelToggleBtnRef = useRef<HTMLButtonElement>(null);

  // Model selection dropdown states
  const [showModelDropdown, setShowModelDropdown] = useState(false);
  const [selectedProviderTab, setSelectedProviderTab] = useState<string | null>(null);
  const [modelSearchQuery, setModelSearchQuery] = useState("");

  // Close dropdown on click outside
  useEffect(() => {
    const handleOutsideClick = (e: MouseEvent) => {
      if (
        dropdownRef.current &&
        !dropdownRef.current.contains(e.target as Node) &&
        modelToggleBtnRef.current &&
        !modelToggleBtnRef.current.contains(e.target as Node)
      ) {
        setShowModelDropdown(false);
      }
    };
    if (showModelDropdown) {
      document.addEventListener("mousedown", handleOutsideClick);
    }
    return () => document.removeEventListener("mousedown", handleOutsideClick);
  }, [showModelDropdown]);


  // Attachment states
  const [attachedFile, setAttachedFile] = useState<File | null>(null);
  const [uploadingFile, setUploadingFile] = useState(false);
  const [uploadSuccess, setUploadSuccess] = useState(false);

  // Reset height when value is cleared
  useEffect(() => {
    if (value === "" && textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
  }, [value]);

  // Auto-resize textarea
  const handleChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    onChange(e.target.value);
    e.target.style.height = "auto";
    e.target.style.height = Math.min(e.target.scrollHeight, 120) + "px";
  };

  // Handle Enter/Shift+Enter
  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (value.trim() && !disabled) {
        const form = e.currentTarget.form;
        if (form) {
          form.dispatchEvent(
            new Event("submit", { bubbles: true, cancelable: true })
          );
        }
      }
    }
  };

  const showToast = useUIStore((s) => s.showToast);

  // Handle file select and background ingestion
  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0];
      setAttachedFile(file);
      setUploadingFile(true);
      setUploadSuccess(false);
      try {
        const { ingestApi } = await import("@/lib/services/api");
        await ingestApi.submitFile(file, ["chat-upload"]);
        setUploadSuccess(true);
        showToast("Đính kèm tư liệu thành công!", "success");
      } catch (err) {
        console.error("Failed to upload attached file:", err);
        showToast("Đính kèm tư liệu thất bại: " + (err instanceof Error ? err.message : "Lỗi hệ thống"), "error");
        setAttachedFile(null);
      } finally {
        setUploadingFile(false);
      }
    }
  };

  return (
    <form onSubmit={onSubmit} className="mx-auto w-full max-w-[760px] px-4 pb-6 relative">


      {/* Attached File Preview Tag */}
      {attachedFile && (
        <div className="w-full mb-3 animate-fade-in text-left">
          <div className="inline-flex items-center gap-2 rounded-lg bg-surface-soft px-3 py-1.5 text-xs text-body border border-hairline shadow-sm">
            <span className="font-semibold truncate max-w-[240px]">📄 {attachedFile.name}</span>
            {uploadingFile ? (
              <div className="flex items-center gap-1.5 ml-1">
                <span className="w-3 h-3 rounded-full border-2 border-coral border-t-transparent animate-spin" />
                <span className="text-[11px] text-muted">Đang tải lên...</span>
              </div>
            ) : uploadSuccess ? (
              <span className="text-[11px] font-bold text-success ml-1 flex items-center gap-0.5">
                ✓ Đã nạp tri thức
              </span>
            ) : (
              <button
                type="button"
                onClick={() => setAttachedFile(null)}
                className="text-soft hover:text-body-strong font-bold ml-1 text-[13px] border-none bg-transparent cursor-pointer"
              >
                ×
              </button>
            )}
          </div>
        </div>
      )}

      <div className="flex min-h-[56px] items-end gap-2.5 rounded-[28px] border border-hairline bg-surface-input px-4 py-2.5 shadow-[0_2px_12px_rgba(0,0,0,0.04)] relative transition-colors focus-within:border-coral/60 focus-within:shadow-[0_2px_16px_rgba(204,120,92,0.1)]">
        {/* Hidden File input */}
        <input
          type="file"
          ref={fileInputRef}
          onChange={handleFileChange}
          style={{ display: "none" }}
          accept=".pdf,.txt,.docx,.md"
        />

        {/* Attachment Button */}
        <button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-muted hover:bg-surface-soft hover:text-body-strong transition-colors mb-0.5 cursor-pointer"
          title="Đính kèm tài liệu"
          aria-label="Đính kèm tài liệu"
        >
          <Paperclip size={17} />
        </button>


        {/* Textarea */}
        <textarea
          ref={textareaRef}
          value={value}
          onChange={handleChange}
          onKeyDown={handleKeyDown}
          placeholder={isKeyMissing ? "Vui lòng cấu hình API Key ở phía trên để trò chuyện..." : (placeholder || "Hỏi về lịch sử Việt Nam 1945–1975...")}
          disabled={disabled || isKeyMissing}
          rows={1}
          spellCheck={false}
          className="max-h-[120px] min-h-9 flex-1 resize-none bg-transparent px-1 py-1.5 text-[15px] leading-5 text-body-strong outline-none placeholder:text-soft focus:outline-none focus:ring-0 focus:border-none"
          style={{ border: 'none', boxShadow: 'none', outline: 'none' }}
        />

        {/* Model Selector inside Input Bar */}
        <div className="relative mb-0.5 self-end">
          <button
            ref={modelToggleBtnRef}
            type="button"
            onClick={() => {
              if (showModelDropdown) {
                setShowModelDropdown(false);
              } else {
                setSelectedProviderTab(null);
                setModelSearchQuery("");
                setShowModelDropdown(true);
              }
            }}
            className="flex h-9 items-center justify-center gap-1.5 px-3 py-1.5 rounded-full bg-surface-soft hover:bg-surface-strong text-muted hover:text-ink transition-colors border border-hairline/40 cursor-pointer text-[12px] font-medium"
          >
            {isKeyMissing ? (
              <>
                <span className="w-1.5 h-1.5 rounded-full bg-error" />
                <span className="font-semibold uppercase tracking-wider text-[10px]">No Key</span>
                <ChevronDown size={10} className="opacity-60" />
              </>
            ) : (
              <>
                <span className="w-1.5 h-1.5 rounded-full bg-success animate-pulse" />
                <span className="font-normal opacity-90 truncate max-w-[80px]">
                  {activeModel.split("/").pop()}
                </span>
                <ChevronDown size={10} className="opacity-60" />
              </>
            )}
          </button>

          {showModelDropdown && (
            <div
              className={cn(
                "absolute right-0 z-50",
                dropdownPosition === "bottom" ? "top-full mt-3" : "bottom-full mb-3"
              )}
            >
              <div
                ref={dropdownRef}
                className={cn(
                  "w-[320px] bg-canvas border border-hairline rounded-[22px] shadow-2xl p-4 flex flex-col gap-3.5 text-left font-sans",
                  dropdownPosition === "bottom" ? "origin-top-right animate-scale-up" : "origin-bottom-right animate-scale-up"
                )}
              >
                {/* Header */}
                <div className="flex items-center justify-between border-b border-hairline/60 pb-2.5">
                  <span className="text-[12px] font-bold text-ink uppercase tracking-wider opacity-85">
                    Mô hình ngôn ngữ
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setShowModelDropdown(false);
                      window.dispatchEvent(new CustomEvent("open_settings", { detail: { tab: "ai_api" } }));
                    }}
                    className="text-[11px] text-coral hover:underline flex items-center gap-1.5 border-0 bg-transparent cursor-pointer font-semibold transition-colors"
                  >
                    <Settings size={12} /> Thiết lập API
                  </button>
                </div>

                {/* Provider selection tabs (Horizontal row) */}
                {(() => {
                  const activeProviders = PROVIDERS.filter((prov) => {
                    const enabledKey = `provider_enabled_${prov.id}`;
                    const isEnabled = localStorage.getItem(enabledKey) !== "false";
                    if (!isEnabled) return false;

                    if (prov.id === "ollama") return true;
                    const keyName = prov.id === "9router" ? "router_key" : `${prov.id}_key`;
                    const key = localStorage.getItem(keyName);
                    return key && key.trim() !== "";
                  });

                  if (activeProviders.length === 0) {
                    return (
                      <div className="text-[11.5px] text-muted py-4 text-center leading-relaxed">
                        Chưa cấu hình hoặc kích hoạt API Key nào.
                      </div>
                    );
                  }

                  const defaultProviderId = activeProviders.some(p => p.id === activeProvider)
                    ? activeProvider
                    : (activeProviders.length > 0 ? activeProviders[0].id : null);
                  const targetProviderId = selectedProviderTab || defaultProviderId;
                  const prov = PROVIDERS.find((p) => p.id === targetProviderId);
                  
                  // In case no active provider or invalid
                  if (!targetProviderId || !prov) return null;

                  let models = [...prov.defaultModels];
                  if (prov.detectKey) {
                    try {
                      const stored = localStorage.getItem(prov.detectKey);
                      if (stored) {
                        const parsed = JSON.parse(stored) as string[];
                        if (parsed.length > 0) {
                          const uniq = Array.from(new Set([...parsed, ...prov.defaultModels]));
                          models = uniq;
                        }
                      }
                    } catch (e) {
                      console.error("Failed to parse detected models", e);
                    }
                  }

                  // Filter by user selected models if defined
                  const selectedKey = `selected_models_${prov.id === "9router" ? "9router" : prov.id}`;
                  const selectedStored = localStorage.getItem(selectedKey);
                  if (selectedStored) {
                    try {
                      const selectedParsed = JSON.parse(selectedStored) as string[];
                      models = models.filter((m) => selectedParsed.includes(m));
                    } catch (e) {
                      console.error("Failed to parse selected models", e);
                    }
                  }

                  const searchKeywords = modelSearchQuery.toLowerCase().split(/\s+/).filter(Boolean);
                  const filteredModels = models.filter((m) => {
                    if (searchKeywords.length === 0) return true;
                    return searchKeywords.every(kw => m.toLowerCase().includes(kw));
                  });

                  return (
                    <>
                      {/* Provider Tabs */}
                      <div className="flex gap-1 p-1 bg-surface-soft rounded-xl border border-hairline/40">
                        {activeProviders.map((p) => {
                          const PIcon = p.icon;
                          const isSelected = targetProviderId === p.id;
                          return (
                            <button
                              key={p.id}
                              type="button"
                              onClick={() => {
                                setSelectedProviderTab(p.id);
                                setModelSearchQuery("");
                              }}
                              className={cn(
                                "flex-1 flex items-center justify-center gap-1.5 py-1.5 rounded-lg text-[12px] font-medium transition-all duration-200 cursor-pointer border-0",
                                isSelected
                                  ? "bg-surface-input text-ink shadow-[0_1px_3px_rgba(0,0,0,0.06)] font-semibold"
                                  : "text-muted hover:text-ink bg-transparent"
                              )}
                            >
                              <PIcon size={13} className={isSelected ? "text-coral" : "text-muted"} />
                              <span>{p.name}</span>
                            </button>
                          );
                        })}
                      </div>

                      {/* Search Bar */}
                      <div className="relative">
                        <Search size={13} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted animate-pulse-slow" />
                        <input
                          type="text"
                          value={modelSearchQuery}
                          onChange={(e) => setModelSearchQuery(e.target.value)}
                          placeholder={`Tìm kiếm mô hình ${prov.name}...`}
                          className="w-full bg-surface-soft border border-hairline/80 rounded-xl pl-9 pr-8 py-2 text-body-sm placeholder:text-muted focus:outline-none focus:border-coral/60 text-ink font-sans"
                        />
                        {modelSearchQuery && (
                          <button
                            type="button"
                            onClick={() => setModelSearchQuery("")}
                            className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted hover:text-ink text-[14px] bg-transparent border-0 cursor-pointer p-1"
                          >
                            ×
                          </button>
                        )}
                      </div>

                      {/* Models List */}
                      <div className="overflow-y-auto h-[200px] flex flex-col gap-1 pr-0.5">
                        {filteredModels.length === 0 ? (
                          <div className="flex-1 flex items-center justify-center text-[11.5px] text-muted py-6 text-center">
                            Không tìm thấy mô hình phù hợp.
                          </div>
                        ) : (
                          filteredModels.map((modelName) => {
                            const isCurrentModel = activeProvider === targetProviderId && activeModel === modelName;
                            
                            let displayPrefix = "";
                            let displayModel = modelName;
                            if (modelName.includes("/")) {
                              const parts = modelName.split("/");
                              displayPrefix = parts.slice(0, -1).join("/");
                              displayModel = parts[parts.length - 1];
                            }

                            return (
                              <button
                                key={modelName}
                                type="button"
                                onClick={() => {
                                  localStorage.setItem("active_provider", targetProviderId);
                                  const keyName = targetProviderId === "9router" ? "router_model" : `${targetProviderId}_model`;
                                  localStorage.setItem(keyName, modelName);
                                  window.dispatchEvent(new Event("llm_settings_changed"));
                                  setShowModelDropdown(false);
                                }}
                                className={cn(
                                  "w-full text-left px-3 py-2 rounded-xl text-body-sm transition-all duration-150 border border-transparent cursor-pointer bg-transparent leading-normal flex items-center justify-between gap-2",
                                  isCurrentModel
                                    ? "bg-coral/10 text-coral font-semibold border-coral/25"
                                    : "text-ink hover:bg-surface-strong hover:text-ink/90"
                                )}
                                title={modelName}
                              >
                                <div className="flex flex-col items-start min-w-0 flex-1">
                                  {displayPrefix && (
                                    <span className={cn(
                                      "text-[8.5px] uppercase tracking-wider font-semibold opacity-70 block w-full truncate",
                                      isCurrentModel ? "text-coral/80" : "text-muted"
                                    )}>
                                      {displayPrefix}
                                    </span>
                                  )}
                                  <span className="text-body-sm font-medium truncate w-full">
                                    {displayModel}
                                  </span>
                                </div>
                                {isCurrentModel && (
                                  <Check size={13} className="flex-shrink-0 text-coral opacity-90" />
                                )}
                              </button>
                            );
                          })
                        )}
                      </div>
                    </>
                  );
                })()}
              </div>
            </div>
          )}
        </div>

        {/* Send / Stop Button */}
        <button
          type={disabled ? "button" : "submit"}
          onClick={disabled ? onStop : undefined}
          disabled={disabled ? false : (isKeyMissing ? true : !value.trim())}
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-surface-dark text-on-dark disabled:bg-coral-disabled disabled:text-on-primary transition-colors disabled:cursor-not-allowed hover:opacity-90 mb-0.5 cursor-pointer"
          title={disabled ? "Dừng" : "Gửi tin nhắn (Enter)"}
          aria-label={disabled ? "Dừng phản hồi" : "Gửi tin nhắn"}
        >
          {disabled ? (
            <Square size={16} className="text-on-dark" />
          ) : (
            <Send size={15} className="text-on-dark ml-0.5" />
          )}
        </button>
      </div>

      {/* Keyboard hint */}
      <div className="mt-2 flex items-center justify-center gap-1.5 text-[10.5px]" style={{ color: "var(--soft)" }}>
        <kbd className="px-1.5 py-0.5 rounded border border-hairline bg-surface-soft font-mono text-[10px]">Enter</kbd>
        <span>gửi</span>
        <span>•</span>
        <kbd className="px-1.5 py-0.5 rounded border border-hairline bg-surface-soft font-mono text-[10px]">Shift + Enter</kbd>
        <span>xuống dòng</span>
      </div>
    </form>
  );
});

/* ========================================
   Chat Page
   ======================================== */

const GROQ_LEGACY_MODEL_MAP: Record<string, string> = {
  "llama3-70b-8192": "llama-3.3-70b-versatile",
  "llama3-8b-8192": "llama-3.1-8b-instant",
  "mixtral-8x7b-32768": "llama-3.3-70b-versatile",
};

function getStoredModel(provider: string) {
  const fallback = provider === "gemini"
    ? "gemini-1.5-pro"
    : provider === "groq"
      ? "llama-3.3-70b-versatile"
      : provider === "openai"
        ? "gpt-4o"
        : provider === "9router"
          ? "gpt-4o"
          : "llama3";
  const keyName = provider === "9router" ? "router_model" : `${provider}_model`;
  const model = localStorage.getItem(keyName) || fallback;
  if (provider !== "groq") return model;
  const normalized = GROQ_LEGACY_MODEL_MAP[model] || model;
  if (normalized !== model) {
    localStorage.setItem("groq_model", normalized);
  }
  return normalized;
}

export function ChatPage() {
  const [query, setQuery] = useState("");
  const [searchParams, setSearchParams] = useSearchParams();

  const {
    messages,
    activeSessionId,
    isStreaming,
    currentStage,
    liveTrace,
    liveReasoningSteps,
    error,
    clearError,
    sendMessage,
    abortStreaming,
  } = useChatStore();

  const processedParamsRef = useRef<string | null>(null);

  useEffect(() => {
    const q = searchParams.get("q") || searchParams.get("query");

    if (q) {
      const paramKey = q;
      if (processedParamsRef.current === paramKey) return;
      processedParamsRef.current = paramKey;

      const handleIncomingParams = async () => {
        const finalQuery = q || "";

        if (finalQuery.trim()) {
          const provider = localStorage.getItem("active_provider") || "openai";
          const keyName = provider === "9router" ? "router_key" : `${provider}_key`;
          const hasKey = provider === "ollama" || !!(localStorage.getItem(keyName)?.trim());
          
          if (hasKey) {
            sendMessage(finalQuery);
          } else {
            setQuery(finalQuery);
          }
        }
      };

      handleIncomingParams();

      const newParams = new URLSearchParams(searchParams);
      newParams.delete("q");
      newParams.delete("query");
      setSearchParams(newParams, { replace: true });
    }
  }, [searchParams, setSearchParams, sendMessage]);

  const [activeProvider, setActiveProvider] = useState(() => localStorage.getItem("active_provider") || "openai");
  const [activeModel, setActiveModel] = useState(() => {
    const provider = localStorage.getItem("active_provider") || "openai";
    return getStoredModel(provider);
  });
  const [isKeyMissing, setIsKeyMissing] = useState(() => {
    const provider = localStorage.getItem("active_provider") || "openai";
    if (provider === "ollama") return false;
    const keyName = provider === "9router" ? "router_key" : `${provider}_key`;
    const key = localStorage.getItem(keyName);
    return !key || key.trim() === "";
  });

  useEffect(() => {
    const handleSettingsChange = () => {
      const provider = localStorage.getItem("active_provider") || "openai";
      setActiveProvider(provider);
      setActiveModel(getStoredModel(provider));

      if (provider === "ollama") {
        setIsKeyMissing(false);
      } else {
        const keyName = provider === "9router" ? "router_key" : `${provider}_key`;
        const key = localStorage.getItem(keyName);
        setIsKeyMissing(!key || key.trim() === "");
      }
    };

    window.addEventListener("llm_settings_changed", handleSettingsChange);
    return () => window.removeEventListener("llm_settings_changed", handleSettingsChange);
  }, []);

  const currentMessages = activeSessionId
    ? messages[activeSessionId] || []
    : [];
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const lastSessionIdRef = useRef<string | null>(null);
  const initialScrollDoneRef = useRef<Record<string, boolean>>({});

  // Auto-scroll to bottom
  useEffect(() => {
    if (!activeSessionId) return;

    const hasScrolledBefore = initialScrollDoneRef.current[activeSessionId];

    if (currentMessages.length > 0) {
      if (!hasScrolledBefore) {
        // First scroll for this session should be instant (auto)
        messagesEndRef.current?.scrollIntoView({ behavior: "auto" });
        initialScrollDoneRef.current[activeSessionId] = true;
      } else {
        // Subsequent scrolls (e.g. streaming or new user message) should be smooth
        messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
      }
    }

    lastSessionIdRef.current = activeSessionId;
  }, [currentMessages, isStreaming, activeSessionId]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const trimmedQuery = query.trim();
    if (!trimmedQuery || isStreaming || isKeyMissing) return;

    setQuery("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
    clearError();

    await sendMessage(trimmedQuery);
  };

  const handleRegenerate = async (msg: Message) => {
    if (isStreaming) return;
    const msgIndex = currentMessages.findIndex((m) => m.id === msg.id);
    if (msgIndex <= 0) return;
    const prevUserMsg = currentMessages[msgIndex - 1];
    if (prevUserMsg && prevUserMsg.role === "user") {
      clearError();
      await sendMessage(prevUserMsg.content);
    }
  };

  const handleSuggestion = (text: string) => {
    setQuery(text);
  };

  // Check if we need to show typing dots (first token not received yet)
  const showTypingDots = isStreaming && currentMessages.length === 0;

  const renderApiWarning = () => {
    if (!error && !isKeyMissing) return null;
    
    const isApiError = isKeyMissing || (error && (
      error.includes("API_KEY_MISSING") ||
      error.toLowerCase().includes("api key") ||
      error.toLowerCase().includes("connect") ||
      error.toLowerCase().includes("unauthorized") ||
      error.toLowerCase().includes("auth") ||
      error.toLowerCase().includes("provider") ||
      error.toLowerCase().includes("configured")
    ));

    if (isApiError) {
      return (
        <div
          className="relative overflow-hidden rounded-2xl border p-4 shadow-sm backdrop-blur-sm animate-fade-in flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-left"
          style={{
            backgroundColor: "var(--surface-soft)",
            borderColor: "var(--hairline)",
            borderLeft: "4px solid var(--amber)",
          }}
        >
          <div className="flex items-start gap-3">
            <div
              className="p-2 rounded-xl mt-0.5 flex-shrink-0 animate-pulse"
              style={{
                backgroundColor: "rgba(232, 165, 90, 0.12)",
                color: "var(--amber)",
              }}
            >
              <Key className="w-5 h-5" />
            </div>
            <div className="space-y-0.5">
              <h4 className="font-display text-[14px] font-semibold leading-tight" style={{ color: "var(--ink)" }}>
                Cấu hình API chưa hoàn thiện
              </h4>
              <p className="text-[12px] leading-relaxed max-w-lg" style={{ color: "var(--body)" }}>
                {isKeyMissing
                  ? `Vui lòng nhập API Key cho nhà cung cấp ${activeProvider.toUpperCase()} để bắt đầu trò chuyện tìm kiếm lịch sử.`
                  : error?.replace("API_KEY_MISSING:", "").trim()}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => {
              window.dispatchEvent(new CustomEvent("open_settings", { detail: { tab: "ai_api" } }));
            }}
            className="flex-shrink-0 flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl text-[12.5px] font-semibold shadow-sm hover:scale-[1.02] active:scale-[0.98] transition-all duration-150 cursor-pointer"
            style={{
              backgroundColor: "var(--coral)",
              color: "var(--on-primary)",
              border: "none",
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.backgroundColor = "var(--coral-hover)";
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.backgroundColor = "var(--coral)";
            }}
          >
            <Settings className="w-3.5 h-3.5 animate-spin-slow" />
            <span>Thiết lập API Key</span>
          </button>
        </div>
      );
    }

    return (
      <div className="rounded-xl border border-error/30 bg-error/10 px-4 py-3 text-body-sm text-error flex items-center justify-between gap-3 shadow-sm animate-fade-in text-left">
        <span>{error}</span>
        <button
          type="button"
          onClick={clearError}
          className="px-2 py-1 rounded-md text-[11px] font-semibold hover:bg-error/20"
        >
          Đóng
        </button>
      </div>
    );
  };

  const isEmpty = currentMessages.length === 0 && !isStreaming;

  return (
    <div
      className="flex flex-col h-full bg-canvas"
    >
      {isEmpty ? (
        <div className="flex-1 overflow-y-auto flex flex-col pt-[18vh] pb-12 px-6">
          <div className="w-full max-w-[820px] mx-auto flex flex-col space-y-8">
            <WelcomeGreeting />
            
            {/* Centered Input Area */}
            <div className="w-full space-y-4">
              {renderApiWarning()}
              <InputBar
                value={query}
                onChange={setQuery}
                onSubmit={handleSubmit}
                disabled={isStreaming}
                onStop={abortStreaming}
                stage={currentStage}
                placeholder="Hỏi về lịch sử Việt Nam 1945–1975..."
                activeProvider={activeProvider}
                activeModel={activeModel}
                isKeyMissing={isKeyMissing}
                dropdownPosition="bottom"
              />
            </div>

            <WelcomeSuggestions onSuggestion={handleSuggestion} />
          </div>
        </div>
      ) : (
        <>
          {/* Messages Container */}
          <div className="flex-1 overflow-y-auto">
            <div style={{ maxWidth: 820, margin: "0 auto", padding: "24px" }}>
              <div className="space-y-8">
                {currentMessages.map((message, index) => (
                  <MessageRow
                    key={message.id}
                    message={message}
                    isLatestMessage={index === currentMessages.length - 1}
                    onRegenerate={
                      index > 0 && currentMessages[index - 1].role === "user"
                        ? () => handleRegenerate(message)
                        : undefined
                    }
                    isStreaming={
                      isStreaming &&
                      index === currentMessages.length - 1 &&
                      message.role === "assistant"
                    }
                    liveTrace={
                      isStreaming &&
                        index === currentMessages.length - 1 &&
                        message.role === "assistant"
                        ? liveTrace
                        : null
                    }
                    liveReasoningSteps={
                      isStreaming &&
                        index === currentMessages.length - 1 &&
                        message.role === "assistant"
                        ? liveReasoningSteps
                        : null
                    }
                    currentStage={
                      isStreaming &&
                        index === currentMessages.length - 1 &&
                        message.role === "assistant"
                        ? currentStage
                        : null
                    }
                  />
                ))}
              </div>

              {/* Typing dots - show when waiting for first token */}
              {showTypingDots && <StreamingIndicator />}

              {/* Scroll anchor */}
              <div ref={messagesEndRef} />
            </div>
          </div>

          {/* Input Bar at the bottom */}
          <div className="w-full">
            <div className="mx-auto mb-4 w-full max-w-[760px] px-4">
              {renderApiWarning()}
            </div>
            <InputBar
              value={query}
              onChange={setQuery}
              onSubmit={handleSubmit}
              disabled={isStreaming}
              onStop={abortStreaming}
              stage={currentStage}
              placeholder="Hỏi về lịch sử Việt Nam 1945–1975..."
              activeProvider={activeProvider}
              activeModel={activeModel}
              isKeyMissing={isKeyMissing}
            />
          </div>
        </>
      )}
    </div>
  );
}
