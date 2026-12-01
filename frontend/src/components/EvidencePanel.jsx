import { useEffect, useMemo, useRef } from "react";
import { highlightSupport } from "../lib/format.js";

/** A page-like view of one retrieved passage. The highlighter marks the
 * sentences that support the answer's claim for this marker. */
export default function EvidencePanel({ source, answer, documentExists, onClose }) {
  const segments = useMemo(
    () => (source ? highlightSupport(source.excerpt, answer || "", source.marker) : []),
    [source, answer]
  );
  const closeRef = useRef(null);

  useEffect(() => {
    if (!source) return;
    closeRef.current?.focus();
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [source, onClose]);

  if (!source) return null;

  return (
    <aside className="evidence" aria-label={`Source ${source.marker}`}>
      <div className="evidence-head">
        <div>
          <p className="evidence-file">{source.filename}</p>
          <p className="evidence-where">
            Page {source.page_number ?? "unknown"}
            {source.distance != null && `, distance ${source.distance.toFixed(3)}`}
          </p>
        </div>
        <button ref={closeRef} type="button" className="icon-button" aria-label="Close source" onClick={onClose}>
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <path d="M4 4l8 8M12 4l-8 8" />
          </svg>
        </button>
      </div>

      <div className="evidence-page">
        <span className="evidence-marker" aria-hidden="true">
          {source.marker}
        </span>
        <p className="evidence-text">
          {segments.map((seg, i) => (seg.hit ? <mark key={i}>{seg.text}</mark> : <span key={i}>{seg.text}</span>))}
        </p>
        <span className="evidence-folio" aria-hidden="true">
          {source.page_number}
        </span>
      </div>

      {!source.cited && (
        <p className="muted small">
          This passage was given to the model as context but the answer does not cite it.
        </p>
      )}
      {!documentExists && (
        <p className="muted small">
          The document has since been removed. This excerpt was saved with the answer.
        </p>
      )}
      <code className="debug-id">{source.chunk_id}</code>
    </aside>
  );
}
