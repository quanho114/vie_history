import { useState, useEffect } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { useChatStore } from "@/stores/chatStore";
import { useAuthStore } from "@/stores/authStore";
import { cn } from "@/lib/utils/cn";
import { t } from "@/lib/services/i18n";
import { authApi } from "@/lib/services/api";
import {
  PlusCircle,
  Plus,
  Search,
  MessageSquare,
  Edit3,
  Settings,
  LogOut,
  Trash2,
  Edit,
  Check,
  X,
  User,
  Key,
  Database,
  Palette,
  Eye,
  EyeOff,
  Sun,
  Moon,
  Globe,
  Sliders,
  CheckCircle2,
  AlertCircle,
  AlertTriangle,
  Loader2,
  ChevronRight,
  Lock,
  Terminal,
} from "lucide-react";

/* ========================================
   Tabler-style SVG Icons
   ======================================== */

function IconSearch({ className = "" }: { className?: string }) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
    >
      <circle cx="11" cy="11" r="8" />
      <path d="m21 21-4.3-4.3" />
    </svg>
  );
}

function IconCollapse({ className = "" }: { className?: string }) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
    >
      <rect width="18" height="18" x="3" y="3" rx="2" />
      <path d="M9 3v18" />
      <path d="m16 15-3-3 3-3" />
    </svg>
  );
}

function IconExpand({ className = "" }: { className?: string }) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
    >
      <rect width="18" height="18" x="3" y="3" rx="2" />
      <path d="M9 3v18" />
      <path d="m13 15 3-3-3-3" />
    </svg>
  );
}

function IconDots({ className = "" }: { className?: string }) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
    >
      <circle cx="12" cy="12" r="1" />
      <circle cx="19" cy="12" r="1" />
      <circle cx="5" cy="12" r="1" />
    </svg>
  );
}

/* ========================================
   Spike-mark SVG Logo (Anthropic style)
   ======================================== */

function SpikeMarkLogo({ size = 18, className = "" }: { size?: number; className?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 100 100"
      fill="currentColor"
      className={className}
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

function IconTaiLieu({ className = "" }: { className?: string }) {
  return (
    <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" className={className}>
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
      <polyline points="14 2 14 8 20 8" />
      <line x1="16" y1="13" x2="8" y2="13" />
      <line x1="16" y1="17" x2="8" y2="17" />
    </svg>
  );
}

/* ========================================
   Nav Items Config
   ======================================== */

const navGroups = [
  {
    label: "DỮ LIỆU",
    items: [
      { to: "/documents", icon: IconTaiLieu, label: "Tư liệu nguồn" },
    ],
  },
].filter((group) => group.items.length > 0);

/* ========================================
   Sidebar Component
   ======================================== */

interface SidebarProps {
  isOpen?: boolean;
  onClose?: () => void;
  isCollapsed?: boolean;
  onToggleCollapse?: () => void;
}

export function Sidebar({
  isOpen = false,
  onClose,
  isCollapsed = false,
  onToggleCollapse,
}: SidebarProps) {
  const { sessions, createSession, setActiveSession, activeSessionId, renameSession, deleteSession, deleteAllSessions, abortStreaming, isStreaming } = useChatStore();
  const { user, logout, updateUserProfile } = useAuthStore();

  const [searchTerm, setSearchTerm] = useState("");
  const [isHeaderHovered, setIsHeaderHovered] = useState(false);

  const [settingsOpen, setSettingsOpen] = useState(false);
  const [activeTab, setActiveTab] = useState<"profile" | "ai_api" | "rag_search" | "preferences">("profile");

  // Profile States
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  // AI & API States
  const [activeProvider, setActiveProvider] = useState("gemini");
  const [geminiKey, setGeminiKey] = useState("");
  const [geminiModel, setGeminiModel] = useState("gemini-1.5-pro");
  const [groqKey, setGroqKey] = useState("");
  const [groqModel, setGroqModel] = useState("llama-3.3-70b-versatile");
  const [openaiKey, setOpenAIKey] = useState("");
  const [openaiModel, setOpenAIModel] = useState("auto");
  const [openaiBaseUrl, setOpenaiBaseUrl] = useState("");
  const [ollamaUrl, setOllamaUrl] = useState("http://localhost:11434");
  const [ollamaModel, setOllamaModel] = useState("llama3");
  const [routerKey, setRouterKey] = useState("");
  const [routerModel, setRouterModel] = useState("auto");
  const [routerUrl, setRouterUrl] = useState("http://localhost:20128/v1");

  // RAG States
  const [ragMode, setRagMode] = useState("hybrid");
  const [chunkLimit, setChunkLimit] = useState(8);
  const [llmTemperature, setLlmTemperature] = useState(0.1);

  // Preference States
  const [theme, setTheme] = useState("light");
  const [language, setLanguage] = useState("vi");

  // Password / API Key visibility
  const [showApiKey, setShowApiKey] = useState(false);

  // Loading, saving, error & success toast states
  const [toast, setToast] = useState<{ type: "success" | "error"; message: string } | null>(null);
  const [saving, setSaving] = useState(false);

  const [detectingModels, setDetectingModels] = useState(false);
  const [detectedModelsOpenai, setDetectedModelsOpenai] = useState<string[]>(() => {
    try {
      const stored = localStorage.getItem("detected_models_openai");
      return stored ? JSON.parse(stored) : [];
    } catch {
      return [];
    }
  });
  const [detectedModelsRouter, setDetectedModelsRouter] = useState<string[]>(() => {
    try {
      const stored = localStorage.getItem("detected_models_9router");
      return stored ? JSON.parse(stored) : [];
    } catch {
      return [];
    }
  });
  const [detectedModelsOllama, setDetectedModelsOllama] = useState<string[]>(() => {
    try {
      const stored = localStorage.getItem("detected_models_ollama");
      return stored ? JSON.parse(stored) : [];
    } catch {
      return [];
    }
  });

  // Provider enabled switches states
  const [geminiEnabled, setGeminiEnabled] = useState(true);
  const [groqEnabled, setGroqEnabled] = useState(true);
  const [openaiEnabled, setOpenaiEnabled] = useState(true);
  const [ollamaEnabled, setOllamaEnabled] = useState(true);
  const [routerEnabled, setRouterEnabled] = useState(true);

  // Selected models subsets states
  const [selectedModelsOpenai, setSelectedModelsOpenai] = useState<string[]>([]);
  const [selectedModelsOllama, setSelectedModelsOllama] = useState<string[]>([]);
  const [selectedModelsRouter, setSelectedModelsRouter] = useState<string[]>([]);

  const [showModelSelector, setShowModelSelector] = useState(false);
  const [modelSelectorProvider, setModelSelectorProvider] = useState("openai");
  const [modelSelectorSearch, setModelSelectorSearch] = useState("");

  const handleDetectModels = async (provider: string) => {
    setDetectingModels(true);
    try {
      let key = "";
      let url = "";
      if (provider === "openai") {
        key = openaiKey;
        url = openaiBaseUrl;
      } else if (provider === "9router") {
        key = routerKey;
        url = routerUrl;
      } else if (provider === "ollama") {
        url = ollamaUrl;
      }

      const res = await authApi.detectModels(provider, key, url);
      if (res && res.models && res.models.length > 0) {
        if (provider === "openai") {
          setDetectedModelsOpenai(res.models);
          localStorage.setItem("detected_models_openai", JSON.stringify(res.models));
          setOpenAIModel(res.models[0]);
          localStorage.setItem("openai_model", res.models[0]);
          window.dispatchEvent(new Event("llm_settings_changed"));
          setModelSelectorProvider("openai");
          setModelSelectorSearch("");
          setShowModelSelector(true);
        } else if (provider === "9router") {
          setDetectedModelsRouter(res.models);
          localStorage.setItem("detected_models_9router", JSON.stringify(res.models));
          setRouterModel(res.models[0]);
          localStorage.setItem("router_model", res.models[0]);
          window.dispatchEvent(new Event("llm_settings_changed"));
          setModelSelectorProvider("9router");
          setModelSelectorSearch("");
          setShowModelSelector(true);
        } else if (provider === "ollama") {
          setDetectedModelsOllama(res.models);
          localStorage.setItem("detected_models_ollama", JSON.stringify(res.models));
          setOllamaModel(res.models[0]);
          localStorage.setItem("ollama_model", res.models[0]);
          window.dispatchEvent(new Event("llm_settings_changed"));
          setModelSelectorProvider("ollama");
          setModelSelectorSearch("");
          setShowModelSelector(true);
        }
        setToast({ type: "success", message: `Phát hiện thành công ${res.models.length} mô hình!` });
      } else {
        setToast({ type: "error", message: "Không tìm thấy mô hình nào." });
      }
    } catch (err) {
      setToast({
        type: "error",
        message: err instanceof Error ? err.message : "Không thể phát hiện mô hình. Vui lòng kiểm tra lại URL và API Key.",
      });
    } finally {
      setDetectingModels(false);
    }
  };

  // Synchronize component state with store whenever modal opens or user profile changes
  useEffect(() => {
    if (settingsOpen && user) {
      setUsername(user.username || "");
      setEmail(user.email || "");
      setPassword(""); // Clear password field on load

      const s = user.settings || {};
      setActiveProvider(s.active_provider || localStorage.getItem("active_provider") || "gemini");

      setGeminiKey(s.gemini_key !== undefined ? s.gemini_key : (localStorage.getItem("gemini_key") || ""));
      setGeminiModel(s.gemini_model || localStorage.getItem("gemini_model") || "gemini-1.5-pro");

      setGroqKey(s.groq_key !== undefined ? s.groq_key : (localStorage.getItem("groq_key") || ""));
      setGroqModel(s.groq_model || localStorage.getItem("groq_model") || "llama-3.3-70b-versatile");

      setOpenAIKey(s.openai_key !== undefined ? s.openai_key : (localStorage.getItem("openai_key") || ""));
      setOpenAIModel(s.openai_model !== undefined ? s.openai_model : (localStorage.getItem("openai_model") || "auto"));
      setOpenaiBaseUrl(s.openai_base_url !== undefined ? s.openai_base_url : (localStorage.getItem("openai_base_url") || ""));

      setOllamaUrl(s.ollama_url || localStorage.getItem("ollama_url") || "http://localhost:11434");
      setOllamaModel(s.ollama_model || localStorage.getItem("ollama_model") || "llama3");

      setRouterKey(s.router_key !== undefined ? s.router_key : (localStorage.getItem("router_key") || ""));
      setRouterModel(s.router_model !== undefined ? s.router_model : (localStorage.getItem("router_model") || "auto"));
      setRouterUrl(s.router_url || localStorage.getItem("router_url") || "http://localhost:20128/v1");

      setRagMode(s.rag_mode || localStorage.getItem("rag_mode") || "hybrid");
      setChunkLimit(Number(s.chunk_limit !== undefined ? s.chunk_limit : (localStorage.getItem("chunk_limit") || 8)));
      setLlmTemperature(Number(s.llm_temperature !== undefined ? s.llm_temperature : (localStorage.getItem("llm_temperature") || 0.1)));

      setTheme(s.theme || localStorage.getItem("theme") || "light");
      setLanguage(s.language || localStorage.getItem("language") || "vi");

      // Load activation switch states
      setGeminiEnabled(s.provider_enabled_gemini !== undefined ? !!s.provider_enabled_gemini : (localStorage.getItem("provider_enabled_gemini") !== "false"));
      setGroqEnabled(s.provider_enabled_groq !== undefined ? !!s.provider_enabled_groq : (localStorage.getItem("provider_enabled_groq") !== "false"));
      setOpenaiEnabled(s.provider_enabled_openai !== undefined ? !!s.provider_enabled_openai : (localStorage.getItem("provider_enabled_openai") !== "false"));
      setOllamaEnabled(s.provider_enabled_ollama !== undefined ? !!s.provider_enabled_ollama : (localStorage.getItem("provider_enabled_ollama") !== "false"));
      setRouterEnabled(s.provider_enabled_9router !== undefined ? !!s.provider_enabled_9router : (localStorage.getItem("provider_enabled_9router") !== "false"));

      // Load selected models subsets
      try {
        const storedOpenai = s.selected_models_openai || localStorage.getItem("selected_models_openai");
        setSelectedModelsOpenai(storedOpenai ? (typeof storedOpenai === 'string' ? JSON.parse(storedOpenai) : storedOpenai) : []);
      } catch {
        setSelectedModelsOpenai([]);
      }
      try {
        const storedOllama = s.selected_models_ollama || localStorage.getItem("selected_models_ollama");
        setSelectedModelsOllama(storedOllama ? (typeof storedOllama === 'string' ? JSON.parse(storedOllama) : storedOllama) : []);
      } catch {
        setSelectedModelsOllama([]);
      }
      try {
        const storedRouter = s.selected_models_9router || localStorage.getItem("selected_models_9router");
        setSelectedModelsRouter(storedRouter ? (typeof storedRouter === 'string' ? JSON.parse(storedRouter) : storedRouter) : []);
      } catch {
        setSelectedModelsRouter([]);
      }

      setShowApiKey(false);
      setToast(null);
    }
  }, [settingsOpen, user]);

  // Listen for global open_settings / settings:open events (e.g. from ChatPage to configure API keys)
  useEffect(() => {
    const handleOpenSettings = (e: Event) => {
      const customEvent = e as CustomEvent;
      const tab = customEvent.detail?.tab || "profile";
      setActiveTab(tab as "profile" | "ai_api" | "rag_search" | "preferences");
      setSettingsOpen(true);
    };
    window.addEventListener("open_settings", handleOpenSettings);
    window.addEventListener("settings:open", handleOpenSettings);
    return () => {
      window.removeEventListener("open_settings", handleOpenSettings);
      window.removeEventListener("settings:open", handleOpenSettings);
    };
  }, []);

  const handleSaveAllSettings = async () => {
    setSaving(true);
    setToast(null);

    const sPayload = {
      active_provider: activeProvider,
      gemini_key: geminiKey,
      gemini_model: geminiModel,
      groq_key: groqKey,
      groq_model: groqModel,
      openai_key: openaiKey,
      openai_model: openaiModel,
      openai_base_url: openaiBaseUrl,
      ollama_url: ollamaUrl,
      ollama_model: ollamaModel,
      router_key: routerKey,
      router_model: routerModel,
      router_url: routerUrl,
      rag_mode: ragMode,
      chunk_limit: chunkLimit,
      llm_temperature: llmTemperature,
      theme: theme,
      language: language,
      provider_enabled_gemini: geminiEnabled,
      provider_enabled_groq: groqEnabled,
      provider_enabled_openai: openaiEnabled,
      provider_enabled_ollama: ollamaEnabled,
      provider_enabled_9router: routerEnabled,
      selected_models_openai: selectedModelsOpenai,
      selected_models_ollama: selectedModelsOllama,
      selected_models_9router: selectedModelsRouter,
    };

    const updatePayload: {
      username?: string;
      email?: string;
      password?: string;
      settings?: Record<string, unknown>;
    } = {
      settings: sPayload as Record<string, unknown>,
    };

    if (username.trim() && username !== user?.username) {
      updatePayload.username = username.trim();
    }
    if (email.trim() && email !== user?.email) {
      updatePayload.email = email.trim();
    }
    if (password) {
      updatePayload.password = password;
    }

    try {
      await updateUserProfile(updatePayload);

      // Save locally to localStorage so that the Chat page and other parts can fetch immediately
      localStorage.setItem("provider_enabled_gemini", String(geminiEnabled));
      localStorage.setItem("provider_enabled_groq", String(groqEnabled));
      localStorage.setItem("provider_enabled_openai", String(openaiEnabled));
      localStorage.setItem("provider_enabled_ollama", String(ollamaEnabled));
      localStorage.setItem("provider_enabled_9router", String(routerEnabled));

      localStorage.setItem("selected_models_openai", JSON.stringify(selectedModelsOpenai));
      localStorage.setItem("selected_models_ollama", JSON.stringify(selectedModelsOllama));
      localStorage.setItem("selected_models_9router", JSON.stringify(selectedModelsRouter));

      window.dispatchEvent(new Event("llm_settings_changed"));

      // Apply the theme immediately
      if (theme === "dark") {
        document.documentElement.classList.add("dark");
      } else {
        document.documentElement.classList.remove("dark");
      }

      setToast({
        type: "success",
        message: t("saved_success"),
      });

      setPassword("");

      // Delay modal closing so user sees the success toast
      setTimeout(() => {
        setSettingsOpen(false);
        setToast(null);
      }, 1500);
    } catch (err) {
      const errorMsg = (err instanceof Error) ? err.message : t("save_failed");
      setToast({
        type: "error",
        message: errorMsg,
      });
    } finally {
      setSaving(false);
    }
  };

  const navigate = useNavigate();
  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [showAllSessions, setShowAllSessions] = useState(false);
  const [deletingSessionId, setDeletingSessionId] = useState<string | null>(null);
  const [isDeletingAll, setIsDeletingAll] = useState(false);
  const [confirmDeleteAll, setConfirmDeleteAll] = useState(false);
  const [sessionError, setSessionError] = useState<string | null>(null);
  const filteredSessions = sessions.filter(session =>
    session.title?.toLowerCase().includes(searchTerm.toLowerCase())
  );
  const visibleSessions = showAllSessions ? filteredSessions : filteredSessions.slice(0, 8);

  const handleNewChat = async () => {
    setSessionError(null);

    // Cancel any ongoing stream before switching
    if (isStreaming) {
      abortStreaming();
    }

    const activeSession = sessions.find((s) => s.id === activeSessionId);
    
    if (activeSession && (activeSession.message_count ?? 0) === 0) {
      navigate("/chat");
      onClose?.();
      return;
    }

    try {
      const session = await createSession(t("new_chat"));
      setActiveSession(session.id);
      navigate("/chat");
      onClose?.();
    } catch (e) {
      console.error("Failed to create new chat:", e);
      setSessionError(e instanceof Error ? e.message : "Không thể tạo cuộc trò chuyện mới.");
    }
  };

  const handleSessionClick = (sessionId: string) => {
    setSessionError(null);
    // Cancel any ongoing stream before switching to another session
    if (isStreaming) {
      abortStreaming();
    }
    setActiveSession(sessionId);
    navigate("/chat");
    onClose?.();
  };

  const handleSaveRename = async (sessionId: string) => {
    if (editTitle.trim()) {
      try {
        await renameSession(sessionId, editTitle.trim());
        setSessionError(null);
      } catch (error) {
        setSessionError(error instanceof Error ? error.message : "Không thể đổi tên cuộc trò chuyện.");
      }
    }
    setEditingSessionId(null);
  };

  const handleDeleteSession = async (sessionId: string) => {
    setDeletingSessionId(sessionId);
    setSessionError(null);
    try {
      await deleteSession(sessionId);
    } catch (error) {
      setSessionError(error instanceof Error ? error.message : "Không thể xóa cuộc trò chuyện.");
    } finally {
      setDeletingSessionId(null);
    }
  };

  const handleDeleteAllSessions = async () => {
    setIsDeletingAll(true);
    setSessionError(null);
    setConfirmDeleteAll(false);
    try {
      await deleteAllSessions();
    } catch (error) {
      setSessionError(error instanceof Error ? error.message : "Không thể xóa tất cả cuộc trò chuyện.");
    } finally {
      setIsDeletingAll(false);
    }
  };

  const translatedLabel = (to: string, fallback: string) => {
    switch (to) {
      case "/chat": return "Trang chủ";
      case "/documents": return "Tư liệu nguồn";
      default: return fallback;
    }
  };

  return (
    <>
      {/* Mobile Overlay */}
      {isOpen && (
        <div
          className="fixed inset-0 bg-black/20 z-50 md:hidden"
          onClick={onClose}
          aria-hidden="true"
        />
      )}

      <aside
        className={cn(
          "sidebar",
          isOpen ? "open" : "",
          isCollapsed ? "collapsed" : ""
        )}
      >
        {/* Mobile Close Button */}
        <div className="flex items-center justify-between p-4 border-b border-hairline md:hidden">
          <div className="flex items-center">
            <span className="font-semibold text-[18px] text-[#1C2120]" style={{ fontFamily: "var(--font-heading)" }}>
              HistoriAI
            </span>
          </div>
        </div>

        {/* Brand Row with Actions */}
        {!isCollapsed ? (
          <div className="px-5 py-4 flex items-center justify-between flex-shrink-0">
            {/* App Name */}
            <div className="flex items-center gap-2.5">
              <SpikeMarkLogo size={22} className="text-[#D4AF37]" />
              <span className="font-semibold text-xl text-[#1C2120]" style={{ fontFamily: "var(--font-heading)" }}>
                HistoriAI
              </span>
            </div>

            {/* Icon Buttons - Toggle Collapse */}
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={onToggleCollapse}
                className="w-[28px] h-[28px] rounded-lg flex items-center justify-center text-[#737A77] hover:text-[#1C2120] hover:bg-white/40 transition-colors"
                title="Thu nhỏ sidebar"
                aria-label="Thu nhỏ sidebar"
              >
                <IconCollapse className="w-[18px] h-[18px]" />
              </button>
            </div>
          </div>
        ) : (
          <div 
            className="h-[56px] flex items-center justify-center flex-shrink-0"
            onMouseEnter={() => setIsHeaderHovered(true)}
            onMouseLeave={() => setIsHeaderHovered(false)}
          >
            {isHeaderHovered ? (
              <button
                type="button"
                onClick={onToggleCollapse}
                className="w-9 h-9 rounded-xl flex items-center justify-center text-[#737A77] hover:text-[#1C2120] hover:bg-white/40 transition-all duration-150"
                title="Mở rộng sidebar"
                aria-label="Mở rộng sidebar"
              >
                <IconExpand className="w-[18px] h-[18px]" />
              </button>
            ) : (
              <div className="w-9 h-9 flex items-center justify-center">
                <SpikeMarkLogo size={24} className="text-[#D4AF37]" />
              </div>
            )}
          </div>
        )}

        {/* New Chat Button */}
        <div className={cn("flex-shrink-0", isCollapsed ? "py-1 px-1" : "px-3 py-2.5")}>
          <button
            type="button"
            onClick={handleNewChat}
            className={cn(
              "flex items-center justify-center transition-all duration-200 cursor-pointer font-medium border active:scale-[0.98] shadow-sm w-full",
              isCollapsed
                ? "w-8 h-8 mx-auto bg-white hover:bg-neutral-50 text-[#1C2120] rounded-lg border border-[#1C2120]/10"
                : "gap-2 px-3 py-1.5 bg-white hover:bg-neutral-50 text-[#1C2120] rounded-lg border border-[#1C2120]/10 text-[13px]"
            )}
            title={language === "en" ? "New Chat" : "Cuộc trò chuyện mới"}
            aria-label={language === "en" ? "New Chat" : "Cuộc trò chuyện mới"}
          >
            <Plus className="w-3.5 h-3.5 text-[#D4AF37] flex-shrink-0" />
            {!isCollapsed && <span style={{ fontFamily: "var(--font-body-custom)" }}>Cuộc trò chuyện mới</span>}
          </button>
        </div>

        {/* Search input for past chats */}
        {!isCollapsed && (
          <div className="px-3 pb-2 flex-shrink-0">
            <div className="relative">
              <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-muted/80 pointer-events-none" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Tìm cuộc trò chuyện..."
                className="w-full pl-9 pr-8 py-2 rounded-xl border border-hairline/60 bg-surface-soft/40 focus:bg-white focus:border-[#cc785c]/60 focus:shadow-[0_0_0_2px_rgba(204,120,92,0.06)] text-[12.5px] text-ink placeholder:text-muted/70 transition-all outline-none font-sans"
              />
              {searchTerm && (
                <button
                  type="button"
                  onClick={() => setSearchTerm("")}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted hover:text-ink text-[14px] bg-transparent border-0 cursor-pointer p-0.5"
                >
                  ×
                </button>
              )}
            </div>
          </div>
        )}

        {/* Navigation */}
        <nav className={cn("pt-1 pb-1 flex-shrink-0 space-y-1", isCollapsed ? "px-1" : "px-3")}>
          {navGroups.map((group) => (
            <div key={group.label} className="space-y-1 pt-2 first:pt-1">
              {!isCollapsed && (
                <div className="px-3 pt-1 text-[10px] font-semibold text-soft uppercase tracking-wider">
                  {group.label}
                </div>
              )}
              {group.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className={({ isActive }) =>
                    cn(
                      "flex items-center rounded-lg text-[13.5px] font-medium transition-all duration-200 hover:translate-x-1",
                      isCollapsed ? "justify-center w-8 h-8 mx-auto py-0 px-0 hover:translate-x-0" : "gap-2.5 px-3 py-2",
                      isActive
                        ? "bg-[#EBE7E0]/85 text-[#0B3030] shadow-sm font-semibold border border-white/20"
                        : "text-[#1C2120]/80 hover:bg-white/40 hover:text-[#1C2120]"
                    )
                  }
                  onClick={onClose}
                  title={translatedLabel(item.to, item.label)}
                >
                  {({ isActive }) => (
                    <>
                      <item.icon
                        className={cn(
                          "w-[18px] h-[18px] flex-shrink-0",
                          isActive ? "text-[#D4AF37]" : "text-[#737A77]"
                        )}
                      />
                      {!isCollapsed && <span style={{ fontFamily: "var(--font-body-custom)" }}>{translatedLabel(item.to, item.label)}</span>}
                    </>
                  )}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>

        {/* Divider */}
        <div className={cn("mt-3 border-t border-hairline", isCollapsed ? "mx-2" : "mx-3")} />

        {/* Recents Section */}
        {!isCollapsed && (
          <div className="flex-1 min-h-0 overflow-y-auto px-3">
            {/* Section Label */}
            <div className="flex items-center justify-between pt-3 pb-1">
              <span className="text-[10px] font-semibold text-soft uppercase tracking-wider" style={{ fontFamily: "var(--font-body-custom)" }}>
                {language === "en" ? "Recent Chats" : "Lịch sử chat"}
              </span>
              {sessions.length > 0 && (
                <button
                  type="button"
                  onClick={() => setConfirmDeleteAll(true)}
                  className="flex items-center gap-1 text-[10px] text-muted hover:text-red-500 transition-colors rounded px-1.5 py-0.5 hover:bg-red-50 dark:hover:bg-red-950/20"
                  title={language === "en" ? "Delete all chats" : "Xóa tất cả đoạn chat"}
                  aria-label={language === "en" ? "Delete all chats" : "Xóa tất cả đoạn chat"}
                >
                  <Trash2 size={10} />
                  <span>{language === "en" ? "Clear all" : "Xóa tất cả"}</span>
                </button>
              )}
            </div>

            {/* Session List - Interactive rows */}
            <div className="space-y-1">
              {sessionError && (
                <p className="text-[11px] text-red-600 bg-red-50 border border-red-100 rounded-md px-2 py-1.5">
                  {sessionError}
                </p>
              )}
              {visibleSessions.map((session) => {
                const isEditing = editingSessionId === session.id;
                const isActive = session.id === activeSessionId;
                const isDeleting = deletingSessionId === session.id;

                if (isEditing) {
                  return (
                    <div
                      key={session.id}
                      className="flex items-center gap-1.5 px-3 py-2 bg-surface-strong rounded-xl border border-hairline/60"
                    >
                      <input
                        type="text"
                        value={editTitle}
                        onChange={(e) => setEditTitle(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") {
                            handleSaveRename(session.id);
                          } else if (e.key === "Escape") {
                            setEditingSessionId(null);
                          }
                        }}
                        className="flex-1 bg-white border border-[#e6dfd8] rounded-lg px-2 py-1 text-[12px] text-ink outline-none font-sans"
                        autoFocus
                      />
                      <button
                        onClick={() => handleSaveRename(session.id)}
                        className="text-[#5db872] hover:text-[#5db872]/85 p-0.5"
                        title={language === "en" ? "Save" : "Lưu"}
                        aria-label={language === "en" ? "Save rename" : "Lưu đổi tên"}
                      >
                        <Check size={14} />
                      </button>
                      <button
                        onClick={() => setEditingSessionId(null)}
                        className="text-[#c64545] hover:text-[#c64545]/85 p-0.5"
                        title={language === "en" ? "Cancel" : "Hủy"}
                        aria-label={language === "en" ? "Cancel rename" : "Hủy đổi tên"}
                      >
                        <X size={14} />
                      </button>
                    </div>
                  );
                }

                return (
                  <div
                    key={session.id}
                    className={cn(
                      "group relative w-full flex items-center justify-between px-3 py-2.5 rounded-xl text-[13px] transition-all duration-150 border border-transparent",
                      isActive
                        ? "bg-[#EBE7E0]/85 text-[#0B3030] font-semibold border-white/20 shadow-sm"
                        : "text-[#1C2120]/80 hover:bg-[#0B3030]/5 hover:text-[#0B3030]"
                    )}
                    onClick={() => handleSessionClick(session.id)}
                    style={{ cursor: "pointer" }}
                  >
                    <div className="flex items-center min-w-0 flex-1">
                      <MessageSquare className="w-3.5 h-3.5 mr-2.5 text-muted/80 group-hover:text-[#0B3030] transition-colors flex-shrink-0" />
                      <span className="truncate pr-8 select-none font-sans">
                        {session.title || (language === "en" ? "Untitled Chat" : "Cuộc trò chuyện")}
                      </span>
                    </div>

                    {/* Action buttons (only visible on hover) */}
                    <div className={cn(
                      "absolute right-2 top-1/2 -translate-y-1/2 opacity-0 group-hover:opacity-100 flex items-center gap-1.5 pl-4 bg-gradient-to-l to-transparent transition-opacity duration-150",
                      isActive
                        ? "from-[#EBE7E0] via-[#EBE7E0]/90"
                        : "from-[#f5f0ea] via-[#f5f0ea]/90"
                    )}>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setEditingSessionId(session.id);
                          setEditTitle(session.title || "");
                        }}
                        className="text-muted hover:text-[#0B3030] p-0.5 transition-colors"
                        title={language === "en" ? "Rename" : "Đổi tên"}
                        aria-label={language === "en" ? "Rename chat" : "Đổi tên đoạn chat"}
                      >
                        <Edit3 size={12} />
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          handleDeleteSession(session.id);
                        }}
                        disabled={isDeleting}
                        className="text-muted hover:text-[#c64545] p-0.5 transition-colors"
                        title={language === "en" ? "Delete" : "Xóa"}
                        aria-label={language === "en" ? "Delete chat" : "Xóa đoạn chat"}
                      >
                        <Trash2 size={12} />
                      </button>
                    </div>
                  </div>
                );
              })}
              {filteredSessions.length === 0 && (
                <p className="text-[12px] text-soft px-3 py-2">
                  {searchTerm 
                    ? (language === "en" ? "No matches found" : "Không tìm thấy kết quả")
                    : (language === "en" ? "No chats yet" : "Chưa có cuộc trò chuyện nào")
                  }
                </p>
              )}
            </div>

            {/* View All Link */}
            {filteredSessions.length > 8 && (
              <button
                onClick={() => setShowAllSessions((value) => !value)}
                className="mt-2 text-[12px] text-coral hover:text-coral-hover font-medium transition-colors"
                aria-label={showAllSessions ? (language === "en" ? "Collapse session list" : "Thu gọn danh sách") : (language === "en" ? `View all ${filteredSessions.length} sessions` : `Xem tất cả ${filteredSessions.length} cuộc trò chuyện`)}
              >
                {showAllSessions
                  ? (language === "en" ? "Collapse ↑" : "Thu gọn ↑")
                  : (language === "en" ? `View all (${filteredSessions.length}) →` : `Xem tất cả (${filteredSessions.length}) →`)
                }
              </button>
            )}
          </div>
        )}

        {/* User Row - Clickable to open settings */}
        <div className={cn("pb-3 pt-2 flex-shrink-0 flex justify-center", isCollapsed ? "px-1" : "px-3")}>
          <button
            type="button"
            onClick={() => setSettingsOpen(true)}
            className={cn(
              "flex items-center rounded-xl hover:bg-white/40 transition-all duration-150 group",
              isCollapsed ? "justify-center w-8 h-8 p-0" : "gap-3 w-full text-left p-1.5"
            )}
            title={user?.username || "Guest"}
          >
            {/* Avatar */}
            <div className="w-8 h-8 rounded-full bg-gradient-to-tr from-[#D4AF37] to-amber-500 flex items-center justify-center flex-shrink-0 group-hover:scale-105 transition-transform duration-150 shadow-sm border border-amber-100/20">
              <span className="text-white text-[13px] font-bold leading-none select-none flex items-center justify-center">
                {user?.username?.[0]?.toUpperCase() || "?"}
              </span>
            </div>

            {/* Name */}
            {!isCollapsed && (
              <div className="flex-1 min-w-0" style={{ fontFamily: "var(--font-body-custom)" }}>
                <p className="text-[13px] font-semibold text-[#1C2120] truncate leading-tight">
                  {user?.username || "Guest"}
                </p>
                <p className="text-[10px] text-[#737A77] mt-0.5 truncate">
                  {t("settings")}
                </p>
              </div>
            )}

            {/* Dots Icon */}
            {!isCollapsed && (
              <div className="w-[26px] h-[26px] rounded-md flex items-center justify-center text-[#737A77] group-hover:text-[#1C2120] transition-colors">
                <IconDots className="w-[18px] h-[18px]" />
              </div>
            )}
          </button>
        </div>

        {/* Bottom Spacer to prevent cutoff */}
        <div className="h-1 flex-shrink-0" />
      </aside>

      {/* Clear All Confirmation Modal */}
      {confirmDeleteAll && (
        <div className="fixed inset-0 z-[1060] flex items-center justify-center bg-black/50 dark:bg-black/75 backdrop-blur-[2px] p-4 animate-fade-in">
          <div className="bg-canvas dark:bg-surface-soft border border-hairline rounded-2xl w-full max-w-md p-6 shadow-2xl relative animate-scale-up flex flex-col gap-4">
            {/* Warning Icon & Title */}
            <div className="flex items-start gap-4">
              <div className="w-10 h-10 rounded-full bg-red-50 dark:bg-red-950/30 flex items-center justify-center flex-shrink-0 text-[#c64545] dark:text-red-400">
                <AlertTriangle className="w-5 h-5 animate-pulse" />
              </div>
              <div className="flex-1">
                <h3 className="font-display text-[17px] font-bold text-ink leading-tight">
                  {language === "en" ? "Clear Chat History?" : "Xóa Lịch sử Trò chuyện?"}
                </h3>
                <p className="text-[12.5px] text-muted mt-2 leading-relaxed">
                  {language === "en" 
                    ? "This action will permanently delete all your chat history. You cannot retrieve them later. Are you sure you want to continue?" 
                    : "Hành động này sẽ xóa vĩnh viễn tất cả lịch sử cuộc trò chuyện của bạn. Bạn sẽ không thể khôi phục lại chúng. Bạn có chắc chắn muốn tiếp tục?"}
                </p>
              </div>
            </div>

            {/* Actions */}
            <div className="flex items-center justify-end gap-2.5 mt-2">
              <button
                type="button"
                onClick={() => setConfirmDeleteAll(false)}
                disabled={isDeletingAll}
                className="px-3.5 py-1.5 rounded-lg text-[12.5px] font-medium text-body hover:bg-surface-strong/60 dark:hover:bg-white/5 border border-hairline transition-all duration-150"
              >
                {language === "en" ? "Cancel" : "Hủy"}
              </button>
              <button
                type="button"
                onClick={async () => {
                  await handleDeleteAllSessions();
                  setConfirmDeleteAll(false);
                }}
                disabled={isDeletingAll}
                className="px-3.5 py-1.5 rounded-lg text-[12.5px] font-semibold text-white bg-[#c64545] hover:bg-[#b03d3d] transition-all duration-150 flex items-center gap-1.5 shadow-sm disabled:opacity-60"
              >
                {isDeletingAll ? (
                  <span>{language === "en" ? "Clearing..." : "Đang xóa..."}</span>
                ) : (
                  <>
                    <Trash2 size={13} />
                    <span>{language === "en" ? "Clear all" : "Xóa tất cả"}</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Model Selector Modal */}
      {showModelSelector && (
        <div className="fixed inset-0 z-[1070] flex items-center justify-center bg-black/50 dark:bg-black/75 backdrop-blur-[2px] p-4 animate-fade-in">
          <div className="bg-canvas dark:bg-surface-soft border border-hairline rounded-2xl w-full max-w-xl max-h-[85vh] p-5 shadow-2xl relative animate-scale-up flex flex-col gap-4">
            
            {/* Header */}
            <div className="flex items-center justify-between border-b border-hairline pb-3">
              <div className="flex items-center gap-2">
                <Terminal size={18} className="text-[#cc785c]" />
                <h3 className="font-display text-[16px] font-bold text-ink">
                  Danh sách mô hình {modelSelectorProvider === "openai" ? "OpenAI" : modelSelectorProvider === "ollama" ? "Ollama" : "9Router"}
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setShowModelSelector(false)}
                className="text-muted hover:text-ink transition-colors p-1 border-0 cursor-pointer bg-transparent"
              >
                <X size={18} />
              </button>
            </div>

            {/* Search */}
            <div className="relative">
              <span className="absolute left-3 top-1/2 -translate-y-1/2 text-muted">
                <IconSearch className="w-4 h-4" />
              </span>
              <input
                type="text"
                placeholder="Tìm kiếm mô hình theo tên..."
                value={modelSelectorSearch}
                onChange={(e) => setModelSelectorSearch(e.target.value)}
                className="w-full bg-surface-soft/20 border border-hairline rounded-lg pl-9 pr-4 py-2 text-[13px] text-ink outline-none focus:border-[#cc785c] transition-all"
              />
            </div>

            {/* Models Table / List */}
            <div className="flex-1 overflow-y-auto min-h-[300px] max-h-[50vh] border border-hairline rounded-xl bg-surface-soft/10 divide-y divide-hairline">
              {(() => {
                const models =
                  modelSelectorProvider === "openai"
                    ? detectedModelsOpenai
                    : modelSelectorProvider === "ollama"
                    ? detectedModelsOllama
                    : detectedModelsRouter;

                const selectedList = 
                  modelSelectorProvider === "openai"
                    ? selectedModelsOpenai
                    : modelSelectorProvider === "ollama"
                    ? selectedModelsOllama
                    : selectedModelsRouter;

                const setSelectedList = 
                  modelSelectorProvider === "openai"
                    ? setSelectedModelsOpenai
                    : modelSelectorProvider === "ollama"
                    ? setSelectedModelsOllama
                    : setSelectedModelsRouter;

                const toggleModelSelected = (modelName: string) => {
                  const currentSelected = selectedList.length === 0 ? models : selectedList;
                  if (currentSelected.includes(modelName)) {
                    setSelectedList(currentSelected.filter(m => m !== modelName));
                  } else {
                    setSelectedList([...currentSelected, modelName]);
                  }
                };

                const filtered = models.filter((m) =>
                  m.toLowerCase().includes(modelSelectorSearch.toLowerCase())
                );

                if (filtered.length === 0) {
                  return (
                    <div className="flex flex-col items-center justify-center py-12 text-center text-muted">
                      <AlertCircle className="w-8 h-8 text-soft mb-2" />
                      <p className="text-sm">Không tìm thấy mô hình nào.</p>
                      <p className="text-xs mt-1">
                        Hãy thử thay đổi từ khóa tìm kiếm hoặc bấm nút "Phát hiện" bên ngoài.
                      </p>
                    </div>
                  );
                }

                return filtered.map((modelName) => {
                  const isChecked = selectedList.length === 0 || selectedList.includes(modelName);
                  const isCurrentActive = 
                    modelSelectorProvider === "openai"
                      ? openaiModel === modelName
                      : modelSelectorProvider === "ollama"
                      ? ollamaModel === modelName
                      : routerModel === modelName;

                  return (
                    <div
                      key={modelName}
                      className="px-4 py-2.5 hover:bg-surface-strong/30 transition-colors flex items-center justify-between text-[13px] text-ink gap-3"
                    >
                      {/* Left: Checkbox & Name */}
                      <div className="flex items-center gap-3 min-w-0 flex-1">
                        <input
                          type="checkbox"
                          checked={isChecked}
                          onChange={() => toggleModelSelected(modelName)}
                          className="w-4 h-4 text-[#cc785c] border-hairline rounded focus:ring-[#cc785c] cursor-pointer"
                        />
                        <span className="font-mono text-[12.5px] truncate">{modelName}</span>
                      </div>

                      {/* Right: Active Status / Click to Set Active */}
                      <div>
                        {isCurrentActive ? (
                          <span className="text-[11px] bg-[#cc785c]/10 text-[#cc785c] px-2 py-0.5 rounded-md font-semibold">
                            Đang chạy
                          </span>
                        ) : (
                          <button
                            type="button"
                            onClick={() => {
                              if (modelSelectorProvider === "openai") {
                                setOpenAIModel(modelName);
                                localStorage.setItem("openai_model", modelName);
                              } else if (modelSelectorProvider === "ollama") {
                                setOllamaModel(modelName);
                                localStorage.setItem("ollama_model", modelName);
                              } else if (modelSelectorProvider === "9router") {
                                setRouterModel(modelName);
                                localStorage.setItem("router_model", modelName);
                              }
                              window.dispatchEvent(new Event("llm_settings_changed"));
                              setToast({
                                type: "success",
                                message: `Đã chọn mô hình chạy: ${modelName}`,
                              });
                            }}
                            className="text-[11px] text-muted hover:text-[#cc785c] bg-surface-soft hover:bg-[#cc785c]/10 px-2 py-0.5 rounded-md font-medium transition-colors border-0 cursor-pointer"
                          >
                            Chọn
                          </button>
                        )}
                      </div>
                    </div>
                  );
                });
              })()}
            </div>

            {/* Footer */}
            <div className="flex items-center justify-between pt-2 text-[11px] text-muted border-t border-hairline">
              <span>
                Hiển thị {
                  (() => {
                    const models =
                      modelSelectorProvider === "openai"
                        ? detectedModelsOpenai
                        : modelSelectorProvider === "ollama"
                        ? detectedModelsOllama
                        : detectedModelsRouter;
                    return models.filter((m) =>
                      m.toLowerCase().includes(modelSelectorSearch.toLowerCase())
                    ).length;
                  })()
                } trên tổng số {
                  (modelSelectorProvider === "openai"
                    ? detectedModelsOpenai
                    : modelSelectorProvider === "ollama"
                    ? detectedModelsOllama
                    : detectedModelsRouter
                  ).length
                } mô hình.
              </span>
              <button
                type="button"
                onClick={() => setShowModelSelector(false)}
                className="px-3 py-1 bg-[#cc785c] hover:bg-[#b05e43] text-white rounded-lg text-xs font-semibold transition-colors border-0 cursor-pointer shadow-sm"
              >
                Hoàn tất
              </button>
            </div>

          </div>
        </div>
      )}

      {/* Settings Modal */}
      {settingsOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 dark:bg-black/75 backdrop-blur-[3px] p-4 animate-fade-in">
          <div className="bg-canvas dark:bg-surface-soft border border-hairline rounded-2xl w-full max-w-3xl h-[560px] max-h-[85vh] overflow-hidden shadow-2xl relative animate-scale-up flex flex-col">
            {/* Header */}
            <div className="px-5 py-3.5 border-b border-hairline flex items-center justify-between bg-surface-soft/40">
              <div className="flex items-center gap-2 text-[#cc785c]">
                <Settings className="w-4.5 h-4.5 animate-spin-slow" />
                <h3 className="font-display text-[16px] font-semibold text-ink">
                  {t("settings")}
                </h3>
              </div>
          <button
            type="button"
            onClick={() => setSettingsOpen(false)}
            className="w-7 h-7 rounded-full flex items-center justify-center text-muted hover:text-ink hover:bg-surface-strong/60 transition-colors"
            aria-label="Đóng cài đặt"
          >
                <X size={16} />
              </button>
            </div>

            {/* Main Area: Two Columns */}
            <div className="flex-1 flex min-h-0">
              {/* Left Column: Tab Sidebar */}
              <div className="w-48 md:w-52 border-r border-hairline flex flex-col p-2 bg-surface-soft/20 select-none justify-between">
                <div className="flex-1 flex flex-col gap-1 overflow-y-auto">
                  {[
                    { id: "profile", label: t("profile"), icon: User },
                    { id: "ai_api", label: t("ai_api"), icon: Key },
                    { id: "rag_search", label: t("rag_search"), icon: Sliders },
                    { id: "preferences", label: t("preferences"), icon: Palette }
                  ].map((tab) => {
                    const Icon = tab.icon;
                    const isActive = activeTab === tab.id;
                    return (
                      <button
                        key={tab.id}
                        type="button"
                        onClick={() => setActiveTab(tab.id as "profile" | "ai_api" | "rag_search" | "preferences")}
                        className={cn(
                          "flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] font-normal transition-colors text-left w-full border-0 cursor-pointer bg-transparent",
                          isActive
                            ? "bg-surface-strong text-ink font-medium"
                            : "text-body-text hover:bg-surface-strong/40"
                        )}
                      >
                        <Icon className={cn("w-4.5 h-4.5", isActive ? "text-[#cc785c]" : "text-muted")} />
                        <span>{tab.label}</span>
                      </button>
                    );
                  })}
                </div>

                {/* Logout Button */}
                <div className="pt-2 border-t border-hairline mt-2 flex-shrink-0">
                  <button
                    type="button"
                    onClick={() => {
                      logout();
                      setSettingsOpen(false);
                    }}
                    className="flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] font-normal text-red-600 hover:bg-red-50 dark:hover:bg-red-950/20 transition-colors text-left w-full border-0 cursor-pointer bg-transparent"
                    aria-label={t("logout")}
                  >
                    <LogOut className="w-4.5 h-4.5" />
                    <span>{t("logout")}</span>
                  </button>
                </div>
              </div>

              {/* Right Column: Tab Content */}
              <div className="flex-1 overflow-y-auto p-5 space-y-5 bg-white dark:bg-canvas">
                {/* Profile Tab */}
                {activeTab === "profile" && (
                  <div className="space-y-4 animate-fade-in">
                    <h4 className="font-display text-[15px] font-semibold text-ink border-b border-hairline pb-1.5">
                      {t("personal_info")}
                    </h4>
                    <div className="space-y-3.5">
                      <div className="space-y-1">
                        <label className="text-[12px] font-medium text-body-strong block">{t("username")}</label>
                        <input
                          type="text"
                          value={username}
                          onChange={(e) => setUsername(e.target.value)}
                          className="w-full bg-surface-soft/20 border border-hairline rounded-lg px-3 py-2 text-[13px] text-ink outline-none focus:border-[#cc785c] transition-all"
                        />
                      </div>
                      <div className="space-y-1">
                        <label className="text-[12px] font-medium text-body-strong block">{t("email")}</label>
                        <input
                          type="email"
                          value={email}
                          onChange={(e) => setEmail(e.target.value)}
                          className="w-full bg-surface-soft/20 border border-hairline rounded-lg px-3 py-2 text-[13px] text-ink outline-none focus:border-[#cc785c] transition-all"
                        />
                      </div>
                      <div className="space-y-1">
                        <label className="text-[12px] font-medium text-body-strong block flex items-center gap-1">
                          <Lock className="w-3.5 h-3.5 text-muted" />
                          <span>{language === "en" ? "Change Password" : "Đổi mật khẩu"}</span>
                        </label>
                        <input
                          type="password"
                          placeholder={t("new_password_placeholder")}
                          value={password}
                          onChange={(e) => setPassword(e.target.value)}
                          className="w-full bg-surface-soft/20 border border-hairline rounded-lg px-3 py-2 text-[13px] text-ink outline-none focus:border-[#cc785c] transition-all"
                        />
                      </div>
                    </div>

                    {/* Danger Zone */}
                    <div className="pt-2 border-t border-hairline space-y-2">
                      <h4 className="font-display text-[13px] font-semibold text-red-600 flex items-center gap-1.5">
                        <Trash2 className="w-3.5 h-3.5" />
                        {language === "en" ? "Danger Zone" : "Vùng nguy hiểm"}
                      </h4>
                      <div className="flex items-center justify-between p-3 rounded-xl border border-red-100 bg-red-50/40">
                        <div>
                          <p className="text-[12px] font-medium text-ink">
                            {language === "en" ? "Delete all chats" : "Xóa tất cả đoạn chat"}
                          </p>
                          <p className="text-[11px] text-muted mt-0.5">
                            {language === "en"
                              ? "Permanently removes all conversation history."
                              : "Xóa vĩnh viễn toàn bộ lịch sử trò chuyện."}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteAll(true)}
                          disabled={sessions.length === 0 || isDeletingAll}
                          className="flex-shrink-0 flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-[12px] font-medium text-red-600 border border-red-200 hover:bg-red-100 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                          aria-label={language === "en" ? "Delete all chats" : "Xóa tất cả đoạn chat"}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                          {language === "en" ? "Delete all" : "Xóa tất cả"}
                        </button>
                      </div>
                    </div>
                  </div>
                )}

                {/* AI & API Keys Tab */}
                {activeTab === "ai_api" && (
                  <div className="space-y-4 animate-fade-in">
                    <h4 className="font-display text-[15px] font-semibold text-ink border-b border-hairline pb-1.5">
                      {t("provider")}
                    </h4>
                    <div className="grid grid-cols-5 gap-1.5">
                      {[
                        { id: "gemini", name: "Gemini", icon: SpikeMarkLogo },
                        { id: "groq", name: "Groq", icon: Sliders },
                        { id: "openai", name: "OpenAI", icon: Database },
                        { id: "ollama", name: "Ollama", icon: ChevronRight },
                        { id: "9router", name: "9Router", icon: Terminal }
                      ].map((prov) => {
                        const Icon = prov.icon;
                        const isActive = activeProvider === prov.id;
                        return (
                          <button
                            key={prov.id}
                            type="button"
                            onClick={() => setActiveProvider(prov.id)}
                            className={cn(
                              "flex flex-col items-center justify-center p-2.5 rounded-xl border transition-all duration-200 gap-1.5",
                              isActive
                                ? "border-[#cc785c] bg-white dark:bg-canvas text-[#cc785c] shadow-sm font-semibold"
                                : "border-hairline bg-surface-soft/30 text-muted hover:text-ink hover:bg-surface-soft/80"
                            )}
                          >
                            <Icon size={16} className={isActive ? "text-[#cc785c]" : "text-soft"} />
                            <span className="text-xs">{prov.name}</span>
                          </button>
                        );
                      })}
                    </div>

                    <div className="pt-2 border-t border-hairline space-y-3.5">
                      {activeProvider === "gemini" && (
                        <div className="space-y-3.5 animate-fade-in">
                          {/* Toggle Switch */}
                          <div className="flex items-center justify-between pb-2 border-b border-hairline/40">
                            <span className="text-[12.5px] font-semibold text-body-strong">
                              Kích hoạt Nền tảng Gemini
                            </span>
                            <button
                              type="button"
                              onClick={() => setGeminiEnabled(!geminiEnabled)}
                              className={cn(
                                "relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none",
                                geminiEnabled ? "bg-[#cc785c]" : "bg-surface-strong"
                              )}
                            >
                              <span
                                className={cn(
                                  "pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200 ease-in-out",
                                  geminiEnabled ? "translate-x-4" : "translate-x-0"
                                )}
                              />
                            </button>
                          </div>
                          <div className="space-y-1">
                            <label className="text-[12px] font-medium text-body-strong block">{t("api_key")}</label>
                            <div className="relative">
                              <input
                                type={showApiKey ? "text" : "password"}
                                placeholder="AIzaSy..."
                                value={geminiKey}
                                onChange={(e) => setGeminiKey(e.target.value)}
                                className="w-full bg-surface-soft/20 border border-hairline rounded-lg pl-3 pr-10 py-2 text-[13px] text-ink outline-none focus:border-[#cc785c] transition-all"
                              />
                              <button
                                type="button"
                                onClick={() => setShowApiKey(!showApiKey)}
                                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted hover:text-ink"
                                aria-label={showApiKey ? "Ẩn khóa API" : "Hiện khóa API"}
                              >
                                {showApiKey ? <EyeOff size={16} /> : <Eye size={16} />}
                              </button>
                            </div>
                          </div>
                          <div className="space-y-1">
                            <label className="text-[12px] font-medium text-body-strong block">{t("active_model")}</label>
                            <select
                              value={geminiModel}
                              onChange={(e) => setGeminiModel(e.target.value)}
                              className="w-full bg-surface-soft/20 border border-hairline rounded-lg px-3 py-2 text-[13px] text-ink outline-none focus:border-[#cc785c] transition-all"
                            >
                              <option value="gemini-1.5-pro">Gemini 1.5 Pro</option>
                              <option value="gemini-1.5-flash">Gemini 1.5 Flash</option>
                              <option value="gemini-2.0-flash">Gemini 2.0 Flash</option>
                            </select>
                          </div>
                        </div>
                      )}

                      {activeProvider === "groq" && (
                        <div className="space-y-3.5 animate-fade-in">
                          {/* Toggle Switch */}
                          <div className="flex items-center justify-between pb-2 border-b border-hairline/40">
                            <span className="text-[12.5px] font-semibold text-body-strong">
                              Kích hoạt Nền tảng Groq
                            </span>
                            <button
                              type="button"
                              onClick={() => setGroqEnabled(!groqEnabled)}
                              className={cn(
                                "relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none",
                                groqEnabled ? "bg-[#cc785c]" : "bg-surface-strong"
                              )}
                            >
                              <span
                                className={cn(
                                  "pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200 ease-in-out",
                                  groqEnabled ? "translate-x-4" : "translate-x-0"
                                )}
                              />
                            </button>
                          </div>
                          <div className="space-y-1">
                            <label className="text-[12px] font-medium text-body-strong block">{t("api_key")}</label>
                            <div className="relative">
                              <input
                                type={showApiKey ? "text" : "password"}
                                placeholder="gsk_..."
                                value={groqKey}
                                onChange={(e) => setGroqKey(e.target.value)}
                                className="w-full bg-surface-soft/20 border border-hairline rounded-lg pl-3 pr-10 py-2 text-[13px] text-ink outline-none focus:border-[#cc785c] transition-all"
                              />
                              <button
                                type="button"
                                onClick={() => setShowApiKey(!showApiKey)}
                                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted hover:text-ink"
                                aria-label={showApiKey ? "Ẩn khóa API" : "Hiện khóa API"}
                              >
                                {showApiKey ? <EyeOff size={16} /> : <Eye size={16} />}
                              </button>
                            </div>
                          </div>
                          <div className="space-y-1">
                            <label className="text-[12px] font-medium text-body-strong block">{t("active_model")}</label>
                            <select
                              value={groqModel}
                              onChange={(e) => setGroqModel(e.target.value)}
                              className="w-full bg-surface-soft/20 border border-hairline rounded-lg px-3 py-2 text-[13px] text-ink outline-none focus:border-[#cc785c] transition-all"
                            >
                              <option value="llama-3.3-70b-versatile">Llama 3.3 70B Versatile</option>
                              <option value="llama-3.1-8b-instant">Llama 3.1 8B Instant</option>
                              <option value="meta-llama/llama-4-scout-17b-16e-instruct">Llama 4 Scout 17B 16E Instruct</option>
                            </select>
                          </div>
                        </div>
                      )}

                      {activeProvider === "openai" && (
                        <div className="space-y-3.5 animate-fade-in">
                          {/* Toggle Switch */}
                          <div className="flex items-center justify-between pb-2 border-b border-hairline/40">
                            <span className="text-[12.5px] font-semibold text-body-strong">
                              Kích hoạt Nền tảng OpenAI
                            </span>
                            <button
                              type="button"
                              onClick={() => setOpenaiEnabled(!openaiEnabled)}
                              className={cn(
                                "relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none",
                                openaiEnabled ? "bg-[#cc785c]" : "bg-surface-strong"
                              )}
                            >
                              <span
                                className={cn(
                                  "pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200 ease-in-out",
                                  openaiEnabled ? "translate-x-4" : "translate-x-0"
                                )}
                              />
                            </button>
                          </div>
                          <div className="space-y-1">
                            <label className="text-[12px] font-medium text-body-strong block">{t("api_key")}</label>
                            <div className="relative">
                              <input
                                type={showApiKey ? "text" : "password"}
                                placeholder="sk-proj-..."
                                value={openaiKey}
                                onChange={(e) => setOpenAIKey(e.target.value)}
                                className="w-full bg-surface-soft/20 border border-hairline rounded-lg pl-3 pr-10 py-2 text-[13px] text-ink outline-none focus:border-[#cc785c] transition-all"
                              />
                              <button
                                type="button"
                                onClick={() => setShowApiKey(!showApiKey)}
                                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted hover:text-ink"
                                aria-label={showApiKey ? "Ẩn khóa API" : "Hiện khóa API"}
                              >
                                {showApiKey ? <EyeOff size={16} /> : <Eye size={16} />}
                              </button>
                            </div>
                          </div>
                          <div className="space-y-1">
                            <label className="text-[12px] font-medium text-body-strong block">{t("openai_base_url")}</label>
                            <input
                              type="text"
                              placeholder="https://api.openai.com/v1 (hoặc custom proxy)"
                              value={openaiBaseUrl}
                              onChange={(e) => setOpenaiBaseUrl(e.target.value)}
                              className="w-full bg-surface-soft/20 border border-hairline rounded-lg px-3 py-2 text-[13px] text-ink outline-none focus:border-[#cc785c] transition-all"
                            />
                          </div>
                          <div className="space-y-1">
                            <label className="text-[12px] font-medium text-body-strong block">{t("active_model")}</label>
                            <div className="relative">
                              <input
                                type="text"
                                list="openai-models"
                                placeholder="auto (tự động phát hiện), gpt-4o, ..."
                                value={openaiModel}
                                onChange={(e) => setOpenAIModel(e.target.value)}
                                className="w-full bg-surface-soft/20 border border-hairline rounded-lg pl-3 pr-[100px] py-2 text-[13px] text-ink outline-none focus:border-[#cc785c] transition-all"
                              />
                              <div className="absolute right-1 top-1/2 -translate-y-1/2 flex items-center gap-1">
                                <button
                                  type="button"
                                  onClick={() => {
                                    setModelSelectorProvider("openai");
                                    setModelSelectorSearch("");
                                    setShowModelSelector(true);
                                  }}
                                  title="Xem bảng danh sách mô hình"
                                  className="h-7 w-7 flex items-center justify-center bg-surface-strong hover:bg-surface-strong/80 text-muted hover:text-ink rounded-lg transition-colors border-0 cursor-pointer"
                                >
                                  <Sliders size={12} />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleDetectModels("openai")}
                                  disabled={detectingModels}
                                  className="h-7 px-2 flex items-center gap-1 bg-[#cc785c]/10 text-[#cc785c] hover:bg-[#cc785c]/20 font-medium rounded-lg text-[11px] transition-colors disabled:opacity-50 border-0 cursor-pointer"
                                >
                                  {detectingModels ? (
                                    <Loader2 className="animate-spin" size={12} />
                                  ) : (
                                    "Phát hiện"
                                  )}
                                </button>
                              </div>
                            </div>
                            <datalist id="openai-models">
                              <option value="auto">Tự động phát hiện (Auto Detect)</option>
                              {detectedModelsOpenai.map((model) => (
                                <option key={model} value={model}>{model}</option>
                              ))}
                              <option value="gpt-4o">GPT-4o (OpenAI)</option>
                              <option value="gpt-4-turbo">GPT-4 Turbo (OpenAI)</option>
                              <option value="gpt-3.5-turbo">GPT-3.5 Turbo (OpenAI)</option>
                            </datalist>
                          </div>
                        </div>
                      )}

                      {activeProvider === "ollama" && (
                        <div className="space-y-3.5 animate-fade-in">
                          {/* Toggle Switch */}
                          <div className="flex items-center justify-between pb-2 border-b border-hairline/40">
                            <span className="text-[12.5px] font-semibold text-body-strong">
                              Kích hoạt Nền tảng Ollama
                            </span>
                            <button
                              type="button"
                              onClick={() => setOllamaEnabled(!ollamaEnabled)}
                              className={cn(
                                "relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none",
                                ollamaEnabled ? "bg-[#cc785c]" : "bg-surface-strong"
                              )}
                            >
                              <span
                                className={cn(
                                  "pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200 ease-in-out",
                                  ollamaEnabled ? "translate-x-4" : "translate-x-0"
                                )}
                              />
                            </button>
                          </div>
                          <div className="space-y-1">
                            <label className="text-[12px] font-medium text-body-strong block">{t("ollama_url")}</label>
                            <input
                              type="text"
                              placeholder="http://localhost:11434"
                              value={ollamaUrl}
                              onChange={(e) => setOllamaUrl(e.target.value)}
                              className="w-full bg-surface-soft/20 border border-hairline rounded-lg px-3 py-2 text-[13px] text-ink outline-none focus:border-[#cc785c] transition-all"
                            />
                          </div>
                          <div className="space-y-1">
                            <label className="text-[12px] font-medium text-body-strong block">{t("ollama_model")}</label>
                            <div className="relative">
                              <input
                                type="text"
                                list="ollama-models"
                                placeholder="llama3"
                                value={ollamaModel}
                                onChange={(e) => setOllamaModel(e.target.value)}
                                className="w-full bg-surface-soft/20 border border-hairline rounded-lg pl-3 pr-[100px] py-2 text-[13px] text-ink outline-none focus:border-[#cc785c] transition-all"
                              />
                              <div className="absolute right-1 top-1/2 -translate-y-1/2 flex items-center gap-1">
                                <button
                                  type="button"
                                  onClick={() => {
                                    setModelSelectorProvider("ollama");
                                    setModelSelectorSearch("");
                                    setShowModelSelector(true);
                                  }}
                                  title="Xem bảng danh sách mô hình"
                                  className="h-7 w-7 flex items-center justify-center bg-surface-strong hover:bg-surface-strong/80 text-muted hover:text-ink rounded-lg transition-colors border-0 cursor-pointer"
                                >
                                  <Sliders size={12} />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleDetectModels("ollama")}
                                  disabled={detectingModels}
                                  className="h-7 px-2 flex items-center gap-1 bg-[#cc785c]/10 text-[#cc785c] hover:bg-[#cc785c]/20 font-medium rounded-lg text-[11px] transition-colors disabled:opacity-50 border-0 cursor-pointer"
                                >
                                  {detectingModels ? (
                                    <Loader2 className="animate-spin" size={12} />
                                  ) : (
                                    "Phát hiện"
                                  )}
                                </button>
                              </div>
                            </div>
                            <datalist id="ollama-models">
                              {detectedModelsOllama.map((model) => (
                                <option key={model} value={model}>{model}</option>
                              ))}
                              <option value="llama3">llama3</option>
                              <option value="mistral">mistral</option>
                              <option value="phi3">phi3</option>
                            </datalist>
                          </div>
                        </div>
                      )}

                      {activeProvider === "9router" && (
                        <div className="space-y-3.5 animate-fade-in">
                          {/* Toggle Switch */}
                          <div className="flex items-center justify-between pb-2 border-b border-hairline/40">
                            <span className="text-[12.5px] font-semibold text-body-strong">
                              Kích hoạt Nền tảng 9Router
                            </span>
                            <button
                              type="button"
                              onClick={() => setRouterEnabled(!routerEnabled)}
                              className={cn(
                                "relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors duration-200 ease-in-out focus:outline-none",
                                routerEnabled ? "bg-[#cc785c]" : "bg-surface-strong"
                              )}
                            >
                              <span
                                className={cn(
                                  "pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow ring-0 transition duration-200 ease-in-out",
                                  routerEnabled ? "translate-x-4" : "translate-x-0"
                                )}
                              />
                            </button>
                          </div>
                          <div className="space-y-1">
                            <label className="text-[12px] font-medium text-body-strong block">{t("api_key")}</label>
                            <div className="relative">
                              <input
                                type={showApiKey ? "text" : "password"}
                                placeholder="sk-..."
                                value={routerKey}
                                onChange={(e) => setRouterKey(e.target.value)}
                                className="w-full bg-surface-soft/20 border border-hairline rounded-lg pl-3 pr-10 py-2 text-[13px] text-ink outline-none focus:border-[#cc785c] transition-all"
                              />
                              <button
                                type="button"
                                onClick={() => setShowApiKey(!showApiKey)}
                                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted hover:text-ink"
                                aria-label={showApiKey ? "Ẩn khóa API" : "Hiện khóa API"}
                              >
                                {showApiKey ? <EyeOff size={16} /> : <Eye size={16} />}
                              </button>
                            </div>
                          </div>
                          <div className="space-y-1">
                            <label className="text-[12px] font-medium text-body-strong block">{t("router_url")}</label>
                            <input
                              type="text"
                              placeholder="http://localhost:20128/v1"
                              value={routerUrl}
                              onChange={(e) => setRouterUrl(e.target.value)}
                              className="w-full bg-surface-soft/20 border border-hairline rounded-lg px-3 py-2 text-[13px] text-ink outline-none focus:border-[#cc785c] transition-all"
                            />
                          </div>
                          <div className="space-y-1">
                            <label className="text-[12px] font-medium text-body-strong block">{t("router_model")}</label>
                            <div className="relative">
                              <input
                                type="text"
                                list="router-models"
                                placeholder="auto (tự động phát hiện), gpt-4o, ..."
                                value={routerModel}
                                onChange={(e) => setRouterModel(e.target.value)}
                                className="w-full bg-surface-soft/20 border border-hairline rounded-lg pl-3 pr-[100px] py-2 text-[13px] text-ink outline-none focus:border-[#cc785c] transition-all"
                              />
                              <div className="absolute right-1 top-1/2 -translate-y-1/2 flex items-center gap-1">
                                <button
                                  type="button"
                                  onClick={() => {
                                    setModelSelectorProvider("9router");
                                    setModelSelectorSearch("");
                                    setShowModelSelector(true);
                                  }}
                                  title="Xem bảng danh sách mô hình"
                                  className="h-7 w-7 flex items-center justify-center bg-surface-strong hover:bg-surface-strong/80 text-muted hover:text-ink rounded-lg transition-colors border-0 cursor-pointer"
                                >
                                  <Sliders size={12} />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleDetectModels("9router")}
                                  disabled={detectingModels}
                                  className="h-7 px-2 flex items-center gap-1 bg-[#cc785c]/10 text-[#cc785c] hover:bg-[#cc785c]/20 font-medium rounded-lg text-[11px] transition-colors disabled:opacity-50 border-0 cursor-pointer"
                                >
                                  {detectingModels ? (
                                    <Loader2 className="animate-spin" size={12} />
                                  ) : (
                                    "Phát hiện"
                                  )}
                                </button>
                              </div>
                            </div>
                            <datalist id="router-models">
                              <option value="auto">Tự động phát hiện (Auto Detect)</option>
                              {detectedModelsRouter.map((model) => (
                                <option key={model} value={model}>{model}</option>
                              ))}
                              <option value="gpt-4o">GPT-4o (9Router)</option>
                              <option value="gemini-2.0-flash">Gemini 2.0 Flash (9Router)</option>
                              <option value="claude-3-5-sonnet">Claude 3.5 Sonnet (9Router)</option>
                            </datalist>
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {/* RAG & Search Tab */}
                {activeTab === "rag_search" && (
                  <div className="space-y-5 animate-fade-in">
                    <h4 className="font-display text-[15px] font-semibold text-ink border-b border-hairline pb-1.5">
                      {t("rag_mode")}
                    </h4>

                    <div className="space-y-2.5">
                      {[
                        { id: "hybrid", title: t("rag_hybrid"), desc: language === "en" ? "Retrieves with Vector & BM25 in parallel, combining with RRF." : "Chạy song song Vector & BM25, kết hợp RRF tối ưu." },
                        { id: "vector", title: t("rag_vector"), desc: language === "en" ? "Retrieves solely via semantic embedding similarities." : "Chỉ sử dụng Qdrant Vector search, bỏ qua BM25 search." },
                        { id: "keyword", title: t("rag_keyword"), desc: language === "en" ? "Retrieves solely via BM25 lexical keyword matching." : "Chỉ sử dụng Elasticsearch BM25, bỏ qua Vector search." }
                      ].map((mode) => (
                        <button
                          key={mode.id}
                          type="button"
                          onClick={() => setRagMode(mode.id)}
                          className={cn(
                            "w-full text-left p-3 rounded-xl border transition-all duration-200 flex flex-col gap-1",
                            ragMode === mode.id
                              ? "border-[#cc785c] bg-white dark:bg-canvas shadow-sm"
                              : "border-hairline bg-surface-soft/30 hover:bg-surface-soft/60"
                          )}
                        >
                          <span className={cn("text-xs font-semibold", ragMode === mode.id ? "text-[#cc785c]" : "text-ink")}>
                            {mode.title}
                          </span>
                          <span className="text-[11px] text-muted leading-relaxed">
                            {mode.desc}
                          </span>
                        </button>
                      ))}
                    </div>

                    <div className="pt-2 border-t border-hairline space-y-4">
                      {/* Chunk Limit Slider */}
                      <div className="space-y-1.5">
                        <div className="flex items-center justify-between text-xs">
                          <label className="font-medium text-body-strong">{t("chunk_limit")}</label>
                          <span className="font-mono text-[#cc785c] font-semibold bg-[#cc785c]/10 px-2 py-0.5 rounded">
                            {chunkLimit} chunks
                          </span>
                        </div>
                        <input
                          type="range"
                          min="1"
                          max="20"
                          value={chunkLimit}
                          onChange={(e) => setChunkLimit(Number(e.target.value))}
                          className="w-full h-1.5 bg-surface-soft rounded-lg appearance-none cursor-pointer accent-[#cc785c]"
                        />
                      </div>

                      {/* Temperature Slider */}
                      <div className="space-y-1.5">
                        <div className="flex items-center justify-between text-xs">
                          <label className="font-medium text-body-strong">{t("temperature")}</label>
                          <span className="font-mono text-[#cc785c] font-semibold bg-[#cc785c]/10 px-2 py-0.5 rounded">
                            {llmTemperature.toFixed(1)}
                          </span>
                        </div>
                        <input
                          type="range"
                          min="0.0"
                          max="1.0"
                          step="0.1"
                          value={llmTemperature}
                          onChange={(e) => setLlmTemperature(Number(e.target.value))}
                          className="w-full h-1.5 bg-surface-soft rounded-lg appearance-none cursor-pointer accent-[#cc785c]"
                        />
                      </div>
                    </div>
                  </div>
                )}

                {/* Preferences Tab */}
                {activeTab === "preferences" && (
                  <div className="space-y-5 animate-fade-in">
                    {/* Theme Preference */}
                    <div className="space-y-2">
                      <h4 className="font-display text-[15px] font-semibold text-ink border-b border-hairline pb-1.5">
                        {t("theme")}
                      </h4>
                      <div className="grid grid-cols-2 gap-4 pt-1">
                        <button
                          type="button"
                          onClick={() => setTheme("light")}
                          className={cn(
                            "flex flex-col items-center gap-2.5 p-4 rounded-xl border text-center transition-all duration-200 select-none",
                            theme === "light"
                              ? "border-[#cc785c] bg-white dark:bg-canvas text-[#cc785c] shadow-sm font-medium"
                              : "border-hairline bg-surface-soft/30 text-muted hover:text-ink hover:bg-surface-soft/80"
                          )}
                        >
                          <Sun className="w-5 h-5 text-amber-500" />
                          <span className="text-xs">{t("theme_light")}</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => setTheme("dark")}
                          className={cn(
                            "flex flex-col items-center gap-2.5 p-4 rounded-xl border text-center transition-all duration-200 select-none",
                            theme === "dark"
                              ? "border-[#cc785c] bg-white dark:bg-canvas text-[#cc785c] shadow-sm font-medium"
                              : "border-hairline bg-surface-soft/30 text-muted hover:text-ink hover:bg-surface-soft/80"
                          )}
                        >
                          <Moon className="w-5 h-5 text-indigo-400" />
                          <span className="text-xs">{t("theme_dark")}</span>
                        </button>
                      </div>
                    </div>

                    {/* Language Preference */}
                    <div className="space-y-2 pt-2 border-t border-hairline">
                      <h4 className="font-display text-[15px] font-semibold text-ink border-b border-hairline pb-1.5">
                        {t("language")}
                      </h4>
                      <div className="grid grid-cols-2 gap-4 pt-1">
                        <button
                          type="button"
                          onClick={() => setLanguage("vi")}
                          className={cn(
                            "flex items-center justify-center gap-3 p-4 rounded-xl border transition-all duration-200 select-none",
                            language === "vi"
                              ? "border-[#cc785c] bg-white dark:bg-canvas text-[#cc785c] shadow-sm font-medium"
                              : "border-hairline bg-surface-soft/30 text-muted hover:text-ink hover:bg-surface-soft/80"
                          )}
                        >
                          <Globe className="w-5 h-5 text-emerald-500" />
                          <span className="text-xs font-medium">{t("lang_vi")}</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => setLanguage("en")}
                          className={cn(
                            "flex items-center justify-center gap-3 p-4 rounded-xl border transition-all duration-200 select-none",
                            language === "en"
                              ? "border-[#cc785c] bg-white dark:bg-canvas text-[#cc785c] shadow-sm font-medium"
                              : "border-hairline bg-surface-soft/30 text-muted hover:text-ink hover:bg-surface-soft/80"
                          )}
                        >
                          <Globe className="w-5 h-5 text-sky-500" />
                          <span className="text-xs font-medium">{t("lang_en")}</span>
                        </button>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* Footer */}
            <div className="px-5 py-4 border-t border-hairline bg-surface-soft/40 flex items-center justify-between gap-4">
              {/* Toast Messages */}
              <div className="flex-1 min-w-0">
                {toast && (
                  <div className={cn(
                    "flex items-center gap-2 p-2 rounded-lg text-xs font-medium animate-fade-in transition-all",
                    toast.type === "success"
                      ? "bg-emerald-50 dark:bg-emerald-950/20 text-emerald-800 dark:text-emerald-400 border border-emerald-200/50 dark:border-emerald-900/40"
                      : "bg-red-50 dark:bg-red-950/20 text-red-800 dark:text-red-400 border border-red-200/50 dark:border-red-900/40"
                  )}>
                    {toast.type === "success" ? <CheckCircle2 size={15} /> : <AlertCircle size={15} />}
                    <span className="truncate">{toast.message}</span>
                  </div>
                )}
              </div>

              {/* Action Buttons */}
              <div className="flex items-center gap-2 flex-shrink-0">
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => setSettingsOpen(false)}
                  className="px-3.5 py-1.5 rounded-lg text-[13px] font-medium border border-hairline text-muted hover:text-ink hover:bg-surface-strong/50 transition-all disabled:opacity-50 select-none"
                >
                  {t("cancel")}
                </button>
                <button
                  type="button"
                  disabled={saving}
                  onClick={handleSaveAllSettings}
                  className="px-4 py-1.5 rounded-lg text-[13px] font-medium bg-[#cc785c] text-white hover:bg-[#a9583e] transition-all shadow-sm flex items-center gap-1.5 disabled:opacity-75 select-none"
                >
                  {saving ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      <span>{t("loading")}</span>
                    </>
                  ) : (
                    <span>{t("save_settings")}</span>
                  )}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

/* ========================================
   Export Components
   ======================================== */

export { SpikeMarkLogo };
