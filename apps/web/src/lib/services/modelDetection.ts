const MASKED_API_KEYS = new Set(["••••••••", "********"]);

export function hasUsableApiKey(apiKey: string): boolean {
  const normalized = apiKey.trim();
  return normalized.length > 0;
}

