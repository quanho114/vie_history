# Sidebar Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Redesign the sidebar in `Sidebar.tsx` with a primary "Cuộc trò chuyện mới" CTA button, an integrated "Tìm cuộc trò chuyện..." search input, and a modernized "Lịch sử chat" list.

**Architecture:** Update `Sidebar.tsx` markup and styling classes. Align UI aesthetics with the brand system by using green `#0B3030`, gold `#D4AF37`, and soft surface tokens.

**Tech Stack:** React, TailwindCSS, Lucide React icons.

---

### Task 1: Re-structure Sidebar Header & "New Chat" button

**Files:**
- Modify: `apps/web/src/components/layout/Sidebar.tsx`

- [ ] **Step 1: Replace the old Hỏi đáp Agentic nav item with the new primary CTA button**
  Replace lines 640-653 with the redesigned New Chat button.

  ```tsx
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
  ```

- [ ] **Step 2: Commit changes**
  ```bash
  git add apps/web/src/components/layout/Sidebar.tsx
  git commit -m "feat(sidebar): implement premium New Chat CTA button"
  ```

---

### Task 2: Implement Redesigned Search Bar Below New Chat

**Files:**
- Modify: `apps/web/src/components/layout/Sidebar.tsx`

- [ ] **Step 1: Move and style the search history input field**
  Update the search bar block (currently lines 694-708) and place it immediately after the New Chat button section.

  ```tsx
  {/* Search input for past chats */}
  {!isCollapsed && (
    <div className="px-3 pb-2 flex-shrink-0">
      <div className="relative">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-muted/80 pointer-events-none" />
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
  ```

- [ ] **Step 2: Commit changes**
  ```bash
  git add apps/web/src/components/layout/Sidebar.tsx
  git commit -m "feat(sidebar): redesign search input below New Chat button"
  ```

---

### Task 3: Redesign the Chat History List Items

**Files:**
- Modify: `apps/web/src/components/layout/Sidebar.tsx`

- [ ] **Step 1: Style the list container and individual list items**
  Update the "recent_chats" section (currently lines 713-800) to include the prefix icon `MessageSquare` and the hovering action buttons container.

  ```tsx
  {/* Recents Section */}
  {!isCollapsed && (
    <div className="flex-1 min-h-0 overflow-y-auto px-3">
      {/* Section Label */}
      <div className="flex items-center justify-between pt-3 pb-1">
        <span className="text-[10px] font-semibold text-soft uppercase tracking-wider" style={{ fontFamily: "var(--font-body-custom)" }}>
          Lịch sử chat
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
                  className="flex-1 bg-white border border-[#e6dfd8] rounded-lg px-2 py-1 text-[12px] text-ink outline-none"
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
                "group relative w-full flex items-center justify-between px-3 py-2.5 rounded-xl text-[13px] text-body-text transition-all duration-150 border border-transparent",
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
                "absolute right-2 top-1/2 -translate-y-1/2 hidden group-hover:flex items-center gap-1.5 pl-4 bg-gradient-to-l to-transparent",
                isActive
                  ? "from-[#e4dfd7] via-[#e4dfd7]/90"
                  : "from-[#faf9f5] via-[#faf9f5]/90 dark:from-[#141413] dark:via-[#141413]/90"
              )}>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    handleStartRename(session.id, session.title || "");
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
                  className="text-muted hover:text-red-500 p-0.5 transition-colors"
                  title={language === "en" ? "Delete" : "Xóa"}
                  aria-label={language === "en" ? "Delete chat" : "Xóa đoạn chat"}
                >
                  <Trash2 size={12} />
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  )}
  ```

- [ ] **Step 2: Check for missing imports at the top of the file**
  Ensure `Plus`, `Search`, `MessageSquare`, `Edit3`, `Check`, `X` are imported from `"lucide-react"`.

- [ ] **Step 3: Commit changes**
  ```bash
  git add apps/web/src/components/layout/Sidebar.tsx
  git commit -m "feat(sidebar): modernize Chat History list items"
  ```
