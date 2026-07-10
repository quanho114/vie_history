export const API_BASE = import.meta.env.VITE_API_BASE_URL || "/api/v1"

export function apiUrl(endpoint: string): string {
  return `${API_BASE}${endpoint}`
}

