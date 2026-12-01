const CITATION = /\[(\d{1,2})\]/;
const MARKER_NUMBER = /^\d{1,2}$/;

const citeLink = (n) => ({ type: "link", url: `#cite-${n}`, children: [{ type: "text", value: n }] });

// With a capturing group, split() alternates plain text and marker numbers.
const splitCitations = (text) =>
  text
    .split(new RegExp(CITATION, "g"))
    .flatMap((part, i) => (i % 2 ? [citeLink(part)] : part ? [{ type: "text", value: part }] : []));

/** If the answer also has "[1]: something" lines, markdown reads [1] (or [2][1])
 * as a reference link. Turn those back into citations. */
function citationsFromReference(node) {
  const id = node.identifier;
  const label = node.children.map((c) => c.value ?? "").join("");
  if (!MARKER_NUMBER.test(id) || !MARKER_NUMBER.test(label)) return [node];
  return label === id ? [citeLink(id)] : [citeLink(label), citeLink(id)];
}

/** Remark plugin: turn bare markers like [2] into links the markdown renderer can
 * hand to a citation chip. It edits the parsed tree rather than the raw string,
 * so code is never rewritten. */
export function remarkCitations() {
  const visit = (node) => {
    if (!node.children) return; // code and inline code have no children
    node.children = node.children.flatMap((child) => {
      if (child.type === "text") return splitCitations(child.value);
      if (child.type === "linkReference") return citationsFromReference(child);
      if (child.type !== "link") visit(child); // never nest a link inside a link
      return [child];
    });
  };
  return visit;
}

export function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function relativeTime(iso) {
  const then = new Date(iso).getTime();
  const diff = (Date.now() - then) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} h ago`;
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

const STOP = new Set(
  "a an the of to in on for and or is are was were be by with as at from that this it its into than then so if not no can will".split(" ")
);
const terms = (s) => new Set((s.toLowerCase().match(/[a-z0-9_]+/g) || []).filter((w) => w.length > 2 && !STOP.has(w)));

/** Split an excerpt into [{text, hit}] segments, marking the sentences that
 * best support the answer sentences citing this marker. */
export function highlightSupport(excerpt, answer, marker) {
  const sentences = excerpt.match(/[^.!?\n]+[.!?]?\s*|\n+/g) || [excerpt];
  // The claim for a marker is the sentence just before it ("... order. [1]" or "... order [1].").
  const claims = [];
  const re = new RegExp(`\\[${marker}\\]`, "g");
  let m;
  while ((m = re.exec(answer))) {
    const before = answer.slice(0, m.index).replace(/(?:\[\d+\]|[\s.!?])+$/, "");
    const cut = Math.max(before.lastIndexOf(". "), before.lastIndexOf("! "), before.lastIndexOf("? "), before.lastIndexOf("\n"));
    claims.push(before.slice(cut + 1));
  }
  const claimTerms = terms(claims.join(" ") || answer);
  if (claimTerms.size === 0) return [{ text: excerpt, hit: false }];

  const scored = sentences.map((text) => {
    const t = terms(text);
    let overlap = 0;
    t.forEach((w) => claimTerms.has(w) && overlap++);
    return { text, score: t.size ? overlap / Math.min(t.size, claimTerms.size) : 0 };
  });
  const best = Math.max(...scored.map((s) => s.score));
  return scored.map(({ text, score }) => ({ text, hit: best > 0.2 && score >= best * 0.6 }));
}

export const pluralDocs = (n) => `${n} ${n === 1 ? "document" : "documents"}`;

/** Normalise an /chat/ask response or a stored message into one shape. */
export function toAssistantMessage(res) {
  return {
    id: res.message_id ?? res.id,
    role: "assistant",
    content: res.answer ?? res.content,
    insufficient: res.insufficient_evidence,
    sources: res.sources ?? [],
    retrieved: res.retrieved ?? null,
    timings: res.timings_ms ?? null,
  };
}
