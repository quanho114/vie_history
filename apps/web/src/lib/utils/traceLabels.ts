/**
 * Human-readable labels for agent traces (non-technical users).
 * Backend may send V2 {event, details} or legacy {agent, action}.
 */

export type TraceLike = {
  agent?: string
  action?: string
  status?: string
  event?: string
  details?: unknown
}

const AGENT_LABELS: Record<string, string> = {
  "orchestrator gateway": "Điều phối",
  supervisor: "Điều phối",
  "research planner": "Lập kế hoạch",
  "retrieval agent": "Tìm tư liệu",
  "evidence builder": "Lọc bằng chứng",
  "evidence grade": "Đánh giá nguồn",
  "reasoning agent": "Soạn câu trả lời",
  "citation verifier": "Kiểm chứng trích dẫn",
  "repair agent": "Chỉnh sửa câu trả lời",
  "final answer gate": "Kiểm tra chất lượng",
  "domain guardrail": "Kiểm tra phạm vi",
  system: "Hệ thống",
  route: "Điều phối",
  research_decision: "Lập kế hoạch",
  tools_executed: "Tìm tư liệu",
  evidence_built: "Lọc bằng chứng",
  answer_composed: "Soạn câu trả lời",
  claims_verified: "Kiểm chứng trích dẫn",
  targeted_repair: "Chỉnh sửa câu trả lời",
  retrieve: "Tìm tư liệu",
  grade: "Đánh giá nguồn",
  compose: "Soạn câu trả lời",
  verify: "Kiểm chứng",
  gate: "Kiểm tra chất lượng",
}

const GRADE_VI: Record<string, string> = {
  Correct: "đủ tin cậy",
  Ambiguous: "một phần",
  Incorrect: "chưa đủ",
}

function looksLikeJson(s: string): boolean {
  const t = s.trim()
  return t.startsWith("{") || t.startsWith("[") || t.includes('{"') || t.includes('["') || t.includes('":')
}

function tryFixTruncatedJson(s: string): string {
  let t = s.trim()
  // Locate start of JSON
  if (!t.startsWith("{") && t.includes('{"')) {
    const idx = t.indexOf('{"')
    t = t.substring(idx)
  }
  if (!t.startsWith("{")) return s

  let braces = 0
  let brackets = 0
  let inString = false
  let escaped = false

  for (let i = 0; i < t.length; i++) {
    const char = t[i]
    if (escaped) {
      escaped = false
      continue
    }
    if (char === '\\') {
      escaped = true
      continue
    }
    if (char === '"') {
      inString = !inString
      continue
    }
    if (inString) continue

    if (char === '{') braces++
    else if (char === '}') braces--
    else if (char === '[') brackets++
    else if (char === ']') brackets--
  }

  // Auto-close string literal
  if (inString) {
    t += '"'
  }
  // Auto-close arrays
  while (brackets > 0) {
    t += ']'
    brackets--
  }
  // Auto-close objects
  while (braces > 0) {
    t += '}'
    braces--
  }

  return t
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (value && typeof value === "object" && !Array.isArray(value)) {
    return value as Record<string, unknown>
  }
  if (typeof value === "string") {
    const t = value.trim()
    if (looksLikeJson(t)) {
      try {
        const fixed = tryFixTruncatedJson(t)
        const parsed = JSON.parse(fixed)
        if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
          return parsed as Record<string, unknown>
        }
      } catch {
        return null
      }
    }
  }
  return null
}

function humanAgent(raw: string | undefined, event?: string): string {
  const key = (raw || event || "system").trim().toLowerCase()
  if (AGENT_LABELS[key]) return AGENT_LABELS[key]
  for (const [k, label] of Object.entries(AGENT_LABELS)) {
    if (key.includes(k) || k.includes(key)) return label
  }
  if (/^[a-z0-9_\s-]+$/i.test(key) && key.length < 40) {
    return "Đang phân tích"
  }
  return raw?.trim() || "Điều phối"
}

function humanizeDetails(
  details: unknown,
  event?: string,
  agentHint?: string
): string {
  const d = asRecord(details)
  if (!d) {
    if (typeof details === "string" && details.trim() && !looksLikeJson(details)) {
      return details.trim()
    }
    return ""
  }

  const mode = String(d.mode || "")
  const grade = d.grade != null ? String(d.grade) : ""
  const gradeVi = GRADE_VI[grade] || (grade ? grade.toLowerCase() : "")
  const count = typeof d.count === "number" ? d.count : undefined
  const next = String(d.next_action || "")
  const chars = typeof d.chars === "number" ? d.chars : undefined
  const coverage =
    typeof d.citation_coverage === "number" ? d.citation_coverage : undefined
  const support =
    typeof d.weighted_claim_support === "number" ? d.weighted_claim_support : undefined
  const covered = Array.isArray(d.covered) ? d.covered.length : undefined
  const gaps = Array.isArray(d.gaps) ? d.gaps.length : undefined
  const publish = d.publish
  const action = String(d.action || "")
  const reason = String(d.reason || d.termination_reason || "")

  const ev = (event || agentHint || "").toLowerCase()

  if (ev.includes("route") || mode === "adaptive" || mode === "fast" || d.budget) {
    if (mode === "fast") return "Kích hoạt chế độ trả lời nhanh (tìm kiếm & tóm tắt từ nguồn)."
    if (mode === "deep") return "Kích hoạt chế độ đối chiếu sâu (xử lý qua nhiều lớp kiểm chứng)."
    if (mode === "adaptive" || d.budget) {
      return "Tự động phân luồng (chế độ thích ứng để đảm bảo độ tin cậy)."
    }
  }

  if (ev.includes("research") || next) {
    if (next === "call_tools") {
      let gapText = ""
      if (Array.isArray(d.gaps) && d.gaps.length > 0) {
        const cleanedGaps = d.gaps
          .map(g => String(g).split(":").pop()?.trim())
          .filter(Boolean)
        if (cleanedGaps.length > 0) {
          gapText = ` để làm rõ: "${cleanedGaps.slice(0, 2).join('", "')}"`
        }
      }
      return gradeVi
        ? `Cần tìm thêm tư liệu${gapText} (độ khớp nguồn hiện tại: ${gradeVi}).`
        : `Lập kế hoạch tìm kiếm thông tin bổ sung để trả lời trọn vẹn.`
    }
    if (next === "compose") {
      return gradeVi
        ? `Thông tin đã đủ tin cậy (${gradeVi}). Bắt đầu biên soạn câu trả lời.`
        : "Thông tin cơ bản đầy đủ. Bắt đầu tổng hợp và soạn thảo."
    }
    if (next === "abstain") {
      return "Tư liệu hiện có chưa đủ độ tin cậy để trả lời chính xác — từ chối tự suy diễn."
    }
  }

  if (ev.includes("tool") || ev.includes("retriev")) {
    if (count != null) {
      return count === 0
        ? "Không tìm thấy đoạn tư liệu tương thích trong cơ sở dữ liệu."
        : `Đã truy xuất được ${count} tài liệu nguồn có thông tin liên quan.`
    }
    return "Đang tra cứu cơ sở dữ liệu và thư viện tài liệu lịch sử."
  }

  if (ev.includes("evidence") || ev.includes("grade") || ev.includes("evidence_built")) {
    const parts: string[] = []
    if (count != null) parts.push(`Đã lọc ${count} đoạn tư liệu đối chứng`)
    if (gradeVi) parts.push(`mức độ khớp nguồn: ${gradeVi}`)
    if (covered != null) parts.push(`phủ ${covered} luận điểm cần làm rõ`)
    if (gaps != null && gaps > 0) parts.push(`còn ${gaps} thông tin chưa khớp`)
    return parts.length ? parts.join(" · ") : "Đang lọc và đánh giá độ chính xác của bằng chứng."
  }

  if (ev.includes("compose") || ev.includes("answer") || chars != null) {
    return chars != null
      ? `Đã biên soạn xong bản thảo (~${chars} ký tự).`
      : "Đang hành văn và biên soạn câu trả lời chính xác theo văn phong nghiên cứu."
  }

  if (ev.includes("verify") || ev.includes("claim") || coverage != null) {
    const pct = (n: number | undefined) =>
      n == null ? null : `${Math.round(n * 100)}%`
    const bits = [
      pct(coverage) ? `độ trích dẫn chính xác ${pct(coverage)}` : null,
      pct(support) ? `tỷ lệ nguồn hỗ trợ ${pct(support)}` : null,
      publish === true ? "độ tin cậy đạt chuẩn" : publish === false ? "cần biên tập chỉnh sửa" : null,
    ].filter(Boolean)
    return bits.length ? `Đối chiếu nguồn chéo: ${bits.join(" · ")}.` : "Đang đối chiếu chéo câu trả lời với tài liệu gốc để kiểm chứng sai sót."
  }

  if (ev.includes("repair") || action.includes("rewrite")) {
    return "Đang tái cấu trúc câu từ để phản ánh chính xác nhất dữ liệu lịch sử gốc."
  }

  if (ev.includes("gate") || reason) {
    if (reason.includes("quality_gate_passed") || reason.includes("soft_publish")) {
      return "Đạt tiêu chuẩn kiểm duyệt chất lượng nghiên cứu — sẵn sàng hiển thị."
    }
    if (reason.includes("extractive")) {
      return "Trích xuất câu trả lời trực tiếp từ tài liệu gốc nhằm loại bỏ hoàn toàn suy diễn."
    }
    if (reason) return `Hoàn tất kiểm tra: ${reason.replace(/_/g, " ")}.`
  }

  if (count != null && gradeVi) return `Tìm thấy ${count} nguồn · độ khớp ${gradeVi}.`
  if (count != null) return `Tìm thấy ${count} kết quả.`
  return "Hoàn thành phân tích bước này."
}

/**
 * Map a raw trace row to labels safe for non-technical end users.
 */
export function humanizeTraceItem(raw: TraceLike | Record<string, unknown> | null | undefined): {
  agent: string
  action: string
  status: string
  event?: string
  details?: unknown
} {
  if (!raw || typeof raw !== "object") {
    return { agent: "Hệ thống", action: "Đang xử lý…", status: "success" }
  }
  const event = typeof raw.event === "string" ? raw.event : undefined
  const agentRaw =
    (typeof raw.agent === "string" && raw.agent.trim()) || event || "System"
  const agent = humanAgent(agentRaw, event)

  let action = typeof raw.action === "string" ? raw.action : ""
  // Prefer humanized details over raw JSON action
  if (!action || looksLikeJson(action) || action === event) {
    const fromDetails = humanizeDetails(raw.details ?? action, event, agentRaw)
    if (fromDetails) action = fromDetails
  } else if (looksLikeJson(action)) {
    action = humanizeDetails(action, event, agentRaw) || "Hoàn tất bước này."
  }

  // Final sanitize: never show raw JSON blobs to users
  if (looksLikeJson(action)) {
    action = humanizeDetails(raw.details ?? action, event, agentRaw) || "Hoàn tất bước này."
  }
  if (!action.trim()) {
    action = "Hoàn tất bước này."
  }

  const status = (typeof raw.status === "string" && raw.status) || "success"
  return { agent, action, status, event, details: raw.details }
}
