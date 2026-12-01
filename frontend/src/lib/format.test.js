import { describe, expect, it } from "vitest";
import { formatBytes, highlightSupport, toAssistantMessage } from "./format.js";

// Citation linking is tested through the rendered answer in AnswerBody.test.js.

describe("formatBytes", () => {
  it("formats sizes", () => {
    expect(formatBytes(500)).toBe("500 B");
    expect(formatBytes(2048)).toBe("2 KB");
    expect(formatBytes(3 * 1024 * 1024)).toBe("3.0 MB");
  });
});

describe("highlightSupport", () => {
  it("marks only the supporting sentence", () => {
    const excerpt = "Riders get push notifications. The idempotency key has a unique constraint. Menus are cached.";
    const segs = highlightSupport(excerpt, "A unique constraint on the idempotency key blocks duplicates [1].", 1);
    expect(segs.filter((s) => s.hit).map((s) => s.text.trim())).toEqual([
      "The idempotency key has a unique constraint.",
    ]);
  });
  it("handles markers placed after the full stop", () => {
    const excerpt = "Riders get push notifications. The idempotency key has a unique constraint.";
    const segs = highlightSupport(excerpt, "- Menus load fast. [2]\n- The key has a unique constraint. [1]", 1);
    expect(segs.filter((s) => s.hit).length).toBe(1);
  });
});

describe("toAssistantMessage", () => {
  it("normalises ask responses", () => {
    const m = toAssistantMessage({ message_id: "m1", answer: "a", insufficient_evidence: false, sources: [] });
    expect(m).toMatchObject({ id: "m1", role: "assistant", content: "a", insufficient: false });
  });
});
