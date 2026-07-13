import assert from "node:assert/strict";
import test from "node:test";

import { hasUsableApiKey } from "../src/lib/services/modelDetection.ts";

test("model detection requires a newly entered API key", () => {
  assert.equal(hasUsableApiKey(""), false);
  assert.equal(hasUsableApiKey("   "), false);
  assert.equal(hasUsableApiKey("••••••••"), false);
  assert.equal(hasUsableApiKey("********"), false);
  assert.equal(hasUsableApiKey("sk-user-entered-key"), true);
});

