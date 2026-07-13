# Design Spec: Sidebar UI/UX Redesign

- **Date**: 2026-07-09
- **Topic**: Sidebar Modernization
- **Author**: Antigravity

## 1. Objective
Redesign the sidebar component (`Sidebar.tsx`) to implement a premium, high-contrast, and intuitive navigation layout. This modernization will emphasize a clear primary "New Chat" call-to-action (CTA), an integrated clean "Search History" bar, and a visually enhanced "Chat History" list with consistent styling, smooth micro-interactions, and professional iconography.

## 2. Layout Structure & Components

The sidebar is divided into three distinct segments from top to bottom:

```
+------------------------------------------+
|  [Logo] HistoriAI                  [<<]  | <- Header & Collapse trigger
+------------------------------------------+
|  [+] Cuộc trò chuyện mới                  | <- New Chat Primary CTA
+------------------------------------------+
|  [Q] Tìm cuộc trò chuyện...          [x] | <- Search Input
+------------------------------------------+
|  TRA CỨU                                 |
|  - [Icon] Tư liệu nguồn                  | <- Navigation list
+------------------------------------------+
|  LỊCH SỬ CHAT                 [Clear All]|
|  - [*] Lịch sử chat item 1      [Edit][x]| <- Chat History list
|  - [*] Lịch sử chat item 2      [Edit][x]| (scrollable flex-1)
+------------------------------------------+
|  [User avatar] Quan              [Config]| <- Profile section
+------------------------------------------+
```

### A. Header (Brand Row)
- Keeps the current branding style with `SpikeMarkLogo`, `HistoriAI` name, and the collapse toggle.

### B. New Chat CTA Button (Hỏi đáp Agentic)
- **Style**:
  - Main button container: `flex w-full items-center justify-center gap-2 px-3 py-1.5 bg-white hover:bg-neutral-50 active:scale-[0.98] text-[#1C2120] rounded-lg shadow-sm border border-[#1C2120]/10 transition-all duration-200 cursor-pointer font-medium text-[13px]`.
  - Icon: `Plus` size 14 colored in gold `text-[#D4AF37]`.
  - Label: *"Cuộc trò chuyện mới"* using `'Albert Sans'` font-family.
- **Collapsed State**:
  - A small square button: `w-8 h-8 mx-auto flex items-center justify-center bg-white hover:bg-neutral-50 rounded-lg text-[#1C2120] border border-[#1C2120]/10 shadow-sm`.
  - Only displays the `Plus` icon.

### C. Search Bar
- **Position**: Placed right below the New Chat button.
- **Style**:
  - Container: `relative px-3 pt-2 pb-1 flex-shrink-0`.
  - Input field: `w-full pl-8.5 pr-8 py-2 rounded-xl border border-hairline/60 bg-surface-soft/40 focus-within:bg-white focus-within:border-[#cc785c]/60 focus-within:shadow-[0_0_0_2px_rgba(204,120,92,0.06)] text-[12.5px] text-ink placeholder:text-muted/70 transition-all outline-none font-sans`.
  - Icon: `Search` size 13 from Lucide icons positioned at `absolute left-6 top-1/2 -translate-y-1/2 text-muted`.
  - Clear button: A small `×` symbol on the right edge of the input to clear active queries.

### D. Navigation Groups
- The main navigation page links ("Tư liệu nguồn", etc.) remain under the navigation section, styled consistently with clean transitions.

### E. Chat History List
- **Title Row**: Displays "LỊCH SỬ CHAT" (using `t("recent_chats")`) alongside a red-hovering trash icon button for "Xóa tất cả" (Clear All).
- **History Items**:
  - Standard item block: `group relative w-full flex items-center justify-between px-3 py-2.5 rounded-xl text-[13px] text-[#1C2120]/85 hover:bg-[#0B3030]/5 hover:text-[#0B3030] transition-all duration-150 cursor-pointer select-none font-sans`.
  - Active item state: `bg-[#EBE7E0]/85 text-[#0B3030] font-semibold border border-white/20`.
  - Prefix icon: `MessageSquare` size 13 `text-muted/80 group-hover:text-[#0B3030] transition-colors mr-2.5 flex-shrink-0`.
  - Right-aligned Action Buttons (Rename & Delete):
    - Placed inside an absolute container on the right edge with a soft fade gradient to avoid text overlap: `absolute right-2 top-1/2 -translate-y-1/2 hidden group-hover:flex items-center gap-1.5 pl-4 bg-gradient-to-l from-[#faf9f5] via-[#faf9f5]/90 to-transparent dark:from-[#141413] dark:via-[#141413]/90`.
    - Edit button: `Edit3` (pencil icon, size 12) styled with hover changes.
    - Delete button: `Trash2` (trash icon, size 12) styled with hover red highlight.

## 3. UI Aesthetics
- **Colors**: Uses the core brand tokens: Green/Teal `#0B3030`, Gold `#D4AF37`, Coral `#cc785c` for focus states, Soft Surface `#f5f0e8`.
- **Typography**: Display elements use EB Garamond/Playfair, body content uses Inter/Albert Sans.
- **Micro-Animations**: Hover animations on list items (background color, icons sliding/fade-in, button active scaling).
