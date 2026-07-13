# Chat Interface Redesign (Gemini Style) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Redesign the chat welcome screen and input bar to match a minimalist Google Gemini-style aesthetic, simplifying the empty state and integrating the model selector inside the input bar.

**Architecture:** 
1. Import `useAuthStore` into `ChatPage.tsx` to retrieve user information.
2. Modify the `EmptyState` component to show only a centered, personalized welcome greeting with a subtle gradient background, removing all legacy cards, lists, and buttons.
3. Reposition the model selector dropdown inside the input bar container on the right side and place a RAG advanced filter toggle button next to the paperclip attachment icon on the left.
4. Update Playwright end-to-end tests to align with the simplified greeting text check.

**Tech Stack:** React, Tailwind CSS, Lucide icons, Zustand, Playwright E2E testing framework.

---

## File Structure

- Modify: `apps/web/src/pages/ChatPage.tsx`
  - Update `EmptyState` component.
  - Update `InputBar` component.
  - Update main `ChatPage` container classes for gradient background.
- Modify: `apps/web/e2e/chat.spec.ts`
  - Update the welcome message assertion to match the redesigned title text.

---

### Task 1: Redesign the Welcome / EmptyState

**Files:**
- Modify: `apps/web/src/pages/ChatPage.tsx:1-550`

- [ ] **Step 1: Add import for useAuthStore**

Modify the top imports of `apps/web/src/pages/ChatPage.tsx` to include `useAuthStore`.

Code change:
```diff
 import { useState, useRef, useEffect, memo, type FormEvent } from "react";
 import { useSearchParams } from "react-router-dom";
 import { useChatStore } from "@/stores/chatStore";
 import { useUIStore } from "@/stores/uiStore";
+import { useAuthStore } from "@/stores/authStore";
 import { cn } from "@/lib/utils/cn";
```

- [ ] **Step 2: Update EmptyState component to simplify greeting**

Simplify `EmptyState` to only show the welcoming `h2` heading, removing the SVG logo, steps, and prompt pills.

Replace `EmptyState` component:
```typescript
function EmptyState({ onSuggestion }: { onSuggestion: (text: string) => void }) {
  const user = useAuthStore((s) => s.user);
  return (
    <div
      className="flex flex-col items-center justify-center h-full px-8 py-12"
      style={{ textAlign: "center" }}
    >
      <h2
        className="mb-8 font-sans font-normal tracking-tight text-center leading-tight text-[#2d2a26] dark:text-stone-200 animate-fade-in"
        style={{
          fontSize: "clamp(24px, 5vw, 40px)",
        }}
      >
        {user?.username ? `Đến lượt bạn rồi, ${user.username} thân mến!` : "Chào mừng đến với HistoriAI"}
      </h2>
    </div>
  );
}
```

- [ ] **Step 3: Add gradient background to ChatPage container**

Modify the background styling in the main return statement of `ChatPage()` component to render a subtle gradient.

Code change:
```diff
   return (
     <div
       className="flex flex-col h-full"
-      style={{ backgroundColor: "var(--canvas)" }}
+      className="flex flex-col h-full bg-gradient-to-tr from-[#f9f8f6] via-[#f3f6f7] to-[#ecf3f5] dark:from-[#141412] dark:via-[#1a1917] dark:to-[#1e2022]"
     >
```

- [ ] **Step 4: Verify visually using typescript check**

Run: `npm run type-check` in `apps/web`
Expected: PASS with no compilation errors.

- [ ] **Step 5: Commit changes**

```bash
git add apps/web/src/pages/ChatPage.tsx
git commit -m "feat: simplify empty welcome state and add background gradient"
```

---

### Task 2: Reposition Model Selector and Filter Toggle inside the Input Bar

**Files:**
- Modify: `apps/web/src/pages/ChatPage.tsx:750-1310`

- [ ] **Step 1: Reposition active model selector dropdown**

Move the dropdown layout configuration from floating above the input container to sitting nested inside it, positioned absolutely above its container trigger.

Remove the floating active model indicator dropdown wrapper (around line 999):
```typescript
      {/* Active Model Indicator Dropdown */}
      <div className="flex items-center justify-center mb-2.5 relative">
        ...
      </div>
```
And integrate it inside the main input bar flexbox container on the right side next to the Send button.

- [ ] **Step 2: Add RAG Filter Toggle next to the Paperclip icon**

In the input row flexbox container:
```tsx
      <div className="flex min-h-[56px] items-end gap-2 rounded-[24px] border border-[#e7e1d8] bg-white px-4 py-2.5 shadow-[0_2px_12px_rgba(0,0,0,0.04)]">
        ...
```
Add the Sliders filter button next to the Paperclip attachment icon.

- [ ] **Step 3: Modify input row styling to be more spacious and rounded**

Update `InputBar` component markup to structure elements as:
- Left: Paperclip Button + Sliders Filter Button
- Middle: Textarea
- Right: Model Selector Dropdown Trigger + Send/Stop Button

Replace the return statement of `InputBar` (from line 890 to 1303) with:
```typescript
  return (
    <form onSubmit={onSubmit} className="mx-auto w-full max-w-[760px] px-4 pb-6 relative">
      {/* Advanced Search Filters Popover */}
      {showFilters && (
        <div className="w-full mb-3 animate-fade-in text-left">
          <div
            className="rounded-2xl border border-[#e7e1d8] bg-white/95 p-4 shadow-[0_10px_25px_rgba(0,0,0,0.06)] backdrop-blur-md"
            style={{ border: "1px solid var(--hairline-soft)" }}
          >
            <div className="flex items-center justify-between mb-3 pb-2 border-b border-[#f5f1ea]">
              <span className="text-[12px] font-bold text-[#2d2a26] uppercase tracking-wider flex items-center gap-1.5">
                <Search size={13} style={{ color: "var(--coral)" }} /> Bộ lọc RAG Nâng cao (Lịch sử 1945–1975)
              </span>
              <button
                type="button"
                onClick={() => setShowFilters(false)}
                className="text-[11px] font-medium hover:underline"
                style={{ color: "var(--coral)" }}
              >
                Đóng bộ lọc
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-[12px]">
              <div>
                <p className="font-semibold text-[#6f675d] mb-2">Thời kỳ lịch sử</p>
                <div className="flex flex-col gap-1.5">
                  <label className="flex items-center gap-2 cursor-pointer text-[#2d2a26] hover:text-black">
                    <input
                      type="checkbox"
                      checked={selectedPeriods.includes("1945-1954")}
                      onChange={(e) => {
                        if (e.target.checked) setSelectedPeriods([...selectedPeriods, "1945-1954"]);
                        else setSelectedPeriods(selectedPeriods.filter(p => p !== "1945-1954"));
                      }}
                      className="cursor-pointer"
                      style={{ accentColor: "var(--coral)" }}
                    />
                    Kháng chiến chống Pháp (1945–1954)
                  </label>
                  <label className="flex items-center gap-2 cursor-pointer text-[#2d2a26] hover:text-black">
                    <input
                      type="checkbox"
                      checked={selectedPeriods.includes("1954-1975")}
                      onChange={(e) => {
                        if (e.target.checked) setSelectedPeriods([...selectedPeriods, "1954-1975"]);
                        else setSelectedPeriods(selectedPeriods.filter(p => p !== "1954-1975"));
                      }}
                      className="cursor-pointer"
                      style={{ accentColor: "var(--coral)" }}
                    />
                    Kháng chiến chống Mỹ (1954–1975)
                  </label>
                </div>
              </div>

              <div>
                <p className="font-semibold text-[#6f675d] mb-2">Kho tri thức liên kết</p>
                <div className="flex flex-col gap-1.5">
                  <label className="flex items-center gap-2 cursor-pointer text-[#2d2a26] hover:text-black">
                    <input
                      type="checkbox"
                      checked={selectedSources.includes("docs")}
                      onChange={(e) => {
                        if (e.target.checked) setSelectedSources([...selectedSources, "docs"]);
                        else setSelectedSources(selectedSources.filter(s => s !== "docs"));
                      }}
                      className="cursor-pointer"
                      style={{ accentColor: "var(--coral)" }}
                    />
                    Tư liệu văn kiện thư viện (RAG Docs)
                  </label>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Attached File Preview Tag */}
      {attachedFile && (
        <div className="w-full mb-3 animate-fade-in text-left">
          <div className="inline-flex items-center gap-2 rounded-lg bg-[#f5f1ea] px-3 py-1.5 text-[12px] text-[#6f675d] border border-[#e7e1d8] shadow-sm">
            <span className="font-semibold truncate max-w-[240px]">📄 {attachedFile.name}</span>
            {uploadingFile ? (
              <div className="flex items-center gap-1.5 ml-1">
                <span className="w-3 h-3 rounded-full border-2 border-[var(--coral)] border-t-transparent animate-spin" />
                <span className="text-[11px] text-[#8a8175]">Đang tải lên...</span>
              </div>
            ) : uploadSuccess ? (
              <span className="text-[11px] font-bold text-[#5db872] ml-1 flex items-center gap-0.5">
                ✓ Đã nạp tri thức
              </span>
            ) : (
              <button
                type="button"
                onClick={() => setAttachedFile(null)}
                className="text-stone-400 hover:text-stone-600 font-bold ml-1 text-[13px] border-none bg-transparent cursor-pointer"
              >
                ×
              </button>
            )}
          </div>
        </div>
      )}

      <div className="flex min-h-[56px] items-end gap-2.5 rounded-[28px] border border-[#e7e1d8] bg-white px-4 py-2.5 shadow-[0_2px_12px_rgba(0,0,0,0.04)] relative">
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
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-[#6f675d] hover:bg-[#f5f1ea] transition-colors mb-0.5 cursor-pointer"
          title="Đính kèm tài liệu"
          aria-label="Đính kèm tài liệu"
        >
          <Paperclip size={17} />
        </button>

        {/* Filter Toggle Button */}
        <button
          type="button"
          onClick={() => setShowFilters(!showFilters)}
          className={cn(
            "flex h-9 w-9 shrink-0 items-center justify-center rounded-full transition-colors mb-0.5 cursor-pointer",
            showFilters ? "text-[var(--coral)] bg-[#cc785c]/10" : "text-[#6f675d] hover:bg-[#f5f1ea]"
          )}
          title="Bộ lọc RAG nâng cao"
          aria-label="Bộ lọc RAG nâng cao"
        >
          <Sliders size={17} />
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
          className="max-h-[120px] min-h-9 flex-1 resize-none bg-transparent px-1 py-1.5 text-[15px] leading-5 text-[#2d2a26] outline-none placeholder:text-[#aaa39a] focus:outline-none focus:ring-0 focus:border-none"
          style={{ border: 'none', boxShadow: 'none', outline: 'none' }}
        />

        {/* Model Selector inside Input Bar */}
        <div className="relative mb-0.5 self-end">
          <button
            type="button"
            onClick={() => setShowModelDropdown(!showModelDropdown)}
            className="flex h-9 items-center justify-center gap-1.5 px-3.5 py-1.5 rounded-full bg-surface-soft hover:bg-surface-strong text-muted hover:text-ink transition-colors border border-hairline/40 cursor-pointer text-[12px] font-medium"
          >
            {isKeyMissing ? (
              <>
                <span className="w-1.5 h-1.5 rounded-full bg-red-400" />
                <span className="font-semibold uppercase tracking-wider text-[10px]">No Key</span>
                <ChevronDown size={10} className="opacity-60" />
              </>
            ) : (
              <>
                <span className="w-1.5 h-1.5 rounded-full bg-[#5db872] animate-pulse" />
                <span className="font-normal opacity-90 truncate max-w-[80px]">
                  {activeModel.split("/").pop()}
                </span>
                <ChevronDown size={10} className="opacity-60" />
              </>
            )}
          </button>

          {showModelDropdown && (
            <div className="absolute bottom-full right-0 mb-3 z-50">
              <div
                ref={dropdownRef}
                className="w-[520px] bg-canvas border border-hairline rounded-[24px] shadow-2xl p-4.5 flex flex-col gap-4 animate-scale-up text-left font-sans"
              >
                {/* Header */}
                <div className="flex items-center justify-between border-b border-hairline pb-3">
                  <span className="text-[12.5px] font-bold text-ink uppercase tracking-wider opacity-85">
                    Cấu hình nhà cung cấp & mô hình
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setShowModelDropdown(false);
                      window.dispatchEvent(new CustomEvent("open_settings", { detail: { tab: "ai_api" } }));
                    }}
                    className="text-[11.5px] text-[#cc785c] hover:underline flex items-center gap-1.5 border-0 bg-transparent cursor-pointer font-semibold transition-colors"
                  >
                    <Settings size={13} /> Thiết lập API
                  </button>
                </div>

                {/* Grid Layout: Left is providers, Right is models of selected provider */}
                <div className="grid grid-cols-12 gap-4.5 min-h-[240px]">
                  {/* Providers Column */}
                  <div className="col-span-4 flex flex-col gap-1.5 border-r border-hairline pr-3.5">
                    <span className="text-[9.5px] font-bold text-muted uppercase tracking-widest mb-1.5">
                      Nhà cung cấp
                    </span>
                    {(() => {
                      const activeProviders = PROVIDERS.filter((prov) => {
                        if (prov.id === "ollama") return true;
                        const keyName = prov.id === "9router" ? "router_key" : `${prov.id}_key`;
                        const key = localStorage.getItem(keyName);
                        return key && key.trim() !== "";
                      });

                      if (activeProviders.length === 0) {
                        return (
                          <div className="text-[11.5px] text-muted py-4 text-center leading-relaxed">
                            Chưa cấu hình API Key nào.
                          </div>
                        );
                      }

                      return activeProviders.map((prov) => {
                        const isSelected = activeProvider === prov.id;
                        const isHovered = (hoveredProvider || activeProvider) === prov.id;
                        const ProvIcon = prov.icon;
                        return (
                          <button
                            key={prov.id}
                            type="button"
                            onMouseEnter={() => {
                              setHoveredProvider(prov.id);
                              setModelSearchQuery("");
                            }}
                            onClick={() => {
                              localStorage.setItem("active_provider", prov.id);
                              const fallbackModel = prov.defaultModels[0];
                              const keyName = prov.id === "9router" ? "router_model" : `${prov.id}_model`;
                              const currentModel = localStorage.getItem(keyName) || fallbackModel;
                              localStorage.setItem(keyName, currentModel);
                              setHoveredProvider(prov.id);
                              window.dispatchEvent(new Event("llm_settings_changed"));
                            }}
                            className={cn(
                              "w-full text-left px-3.5 py-3 rounded-xl text-[13.5px] font-medium flex items-center justify-between transition-all duration-200 border-0 cursor-pointer bg-transparent",
                              isSelected
                                ? "bg-[#cc785c]/10 text-[#cc785c] font-semibold"
                                : isHovered
                                ? "bg-surface-strong text-ink"
                                : "text-muted hover:text-ink"
                            )}
                          >
                            <div className="flex items-center gap-2.5 truncate">
                              <ProvIcon size={15} className={isSelected ? "text-[#cc785c]" : "text-muted"} />
                              <span className="truncate">{prov.name}</span>
                            </div>
                            <ChevronRight size={13} className="opacity-45" />
                          </button>
                        );
                      });
                    })()}
                  </div>

                  {/* Models Column */}
                  <div className="col-span-8 flex flex-col gap-2 pl-1.5">
                    <span className="text-[9.5px] font-bold text-muted uppercase tracking-widest mb-1.5">
                      Mô hình khả dụng
                    </span>
                    
                    <div className="relative mb-1">
                      <input
                        type="text"
                        value={modelSearchQuery}
                        onChange={(e) => setModelSearchQuery(e.target.value)}
                        placeholder="Tìm kiếm mô hình..."
                        className="w-full bg-surface-soft border border-hairline rounded-xl px-3.5 py-2.5 text-[13px] placeholder:text-muted focus:outline-none focus:border-[#cc785c] pr-8 text-ink font-sans"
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

                    <div className="overflow-y-auto h-[220px] flex flex-col gap-0.5 pr-1">
                      {(() => {
                        const activeProviders = PROVIDERS.filter((prov) => {
                          if (prov.id === "ollama") return true;
                          const keyName = prov.id === "9router" ? "router_key" : `${prov.id}_key`;
                          const key = localStorage.getItem(keyName);
                          return key && key.trim() !== "";
                        });

                        const targetProviderId = hoveredProvider || (activeProviders.length > 0 ? activeProviders[0].id : null);
                        if (!targetProviderId) {
                          return (
                            <div className="text-[11.5px] text-muted py-6 text-center leading-relaxed">
                              Vui lòng cấu hình API Key.
                            </div>
                          );
                        }

                        const prov = PROVIDERS.find((p) => p.id === targetProviderId);
                        if (!prov) return null;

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

                        const filtered = models.filter((m) =>
                          m.toLowerCase().includes(modelSearchQuery.toLowerCase())
                        );

                        if (filtered.length === 0) {
                          return (
                            <div className="text-[11.5px] text-muted py-6 text-center">
                              Không tìm thấy mô hình phù hợp.
                            </div>
                          );
                        }

                        return filtered.map((modelName) => {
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
                                "w-full text-left px-3 py-2 rounded-xl text-[12.5px] transition-all duration-150 border-0 cursor-pointer bg-transparent leading-normal flex items-center justify-between gap-2",
                                isCurrentModel
                                  ? "bg-[#cc785c] text-white font-semibold shadow-sm"
                                  : "text-ink hover:bg-surface-strong hover:text-ink/90"
                              )}
                              title={modelName}
                            >
                              <div className="flex flex-col items-start min-w-0 flex-1">
                                {displayPrefix && (
                                  <span className={cn(
                                    "text-[9px] uppercase tracking-wider font-semibold opacity-70 block w-full truncate",
                                    isCurrentModel ? "text-white/80" : "text-muted"
                                  )}>
                                    {displayPrefix}
                                  </span>
                                )}
                                <span className="text-[12.5px] font-medium truncate w-full">
                                  {displayModel}
                                </span>
                              </div>
                              {isCurrentModel && (
                                <Check size={12} className="flex-shrink-0 opacity-90" />
                              )}
                            </button>
                          );
                        });
                      })()}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Send / Stop Button */}
        <button
          type={disabled ? "button" : "submit"}
          onClick={disabled ? onStop : undefined}
          disabled={disabled ? false : (isKeyMissing ? true : !value.trim())}
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#2f2a25] text-white disabled:bg-[#ded9d2] disabled:text-white transition-colors disabled:cursor-not-allowed hover:bg-stone-800 mb-0.5 cursor-pointer"
          title={disabled ? "Dừng" : "Gửi tin nhắn"}
          aria-label={disabled ? "Dừng phản hồi" : "Gửi tin nhắn"}
        >
          {disabled ? (
            <Square size={16} className="text-white" />
          ) : (
            <Send size={15} className="text-white ml-0.5" />
          )}
        </button>
      </div>
    </form>
  );
```

- [ ] **Step 4: Verify visually using typescript check**

Run: `npm run type-check` in `apps/web`
Expected: PASS with no compilation errors.

- [ ] **Step 5: Commit changes**

```bash
git add apps/web/src/pages/ChatPage.tsx
git commit -m "feat: embed active model selector and advanced filter toggle inside input bar"
```

---

### Task 3: Refactor Playwright Tests to Match Simplified Welcome Text

**Files:**
- Modify: `apps/web/e2e/chat.spec.ts`

- [ ] **Step 1: Update welcome message assertion in chat.spec.ts**

Update the Playwright assertion to look for the greeting prefix rather than the exact legacy string.

Code change:
```diff
   test('should display welcome message', async ({ page }) => {
-    await expect(page.getByText(/Chào mừng đến với HistoriAI/i)).toBeVisible();
+    await expect(page.locator('h2')).toBeVisible();
+    await expect(page.locator('h2')).toContainText(/(Đến lượt bạn rồi|Chào mừng đến với HistoriAI)/i);
   });
```

- [ ] **Step 2: Run local test runner**

Run: `npx playwright test chat.spec.ts` in `apps/web/e2e` (with dev servers running in background)
Expected: PASS

- [ ] **Step 3: Commit changes**

```bash
git add apps/web/e2e/chat.spec.ts
git commit -m "test: update playwright chat welcome message assertion"
```
