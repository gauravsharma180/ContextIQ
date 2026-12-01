import { useEffect, useRef } from "react";
import AnswerBody from "./AnswerBody.jsx";
import RetrievalDebug from "./RetrievalDebug.jsx";

export default function ChatThread({ messages, pending, activeSource, onCite, emptyState }) {
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [messages.length, pending]);

  if (messages.length === 0 && !pending) {
    return <div className="thread thread-empty">{emptyState}</div>;
  }

  return (
    <div className="thread" aria-live="polite">
      {messages.map((m) =>
        m.role === "user" ? (
          <p key={m.id} className="question">
            {m.content}
          </p>
        ) : (
          <article key={m.id} className={`answer${m.insufficient ? " is-insufficient" : ""}`}>
            {m.error ? (
              <p className="answer-error" role="alert">
                {m.content}
              </p>
            ) : (
              <AnswerBody
                content={m.content}
                sources={m.sources}
                activeMarker={activeSource?.messageId === m.id ? activeSource.marker : null}
                onCite={(marker) => onCite(m.id, marker)}
              />
            )}
            {m.insufficient && (
              <p className="muted small">
                Try rephrasing, or check which documents are selected in the library.
              </p>
            )}
            {m.sources.length > 0 && (
              <ul className="source-strip" aria-label="Sources">
                {m.sources.map((s) => (
                  <li key={s.marker}>
                    <button
                      type="button"
                      className={`source-tab${s.cited ? "" : " is-uncited"}${
                        activeSource?.messageId === m.id && activeSource.marker === s.marker ? " is-active" : ""
                      }`}
                      onClick={() => onCite(m.id, s.marker)}
                    >
                      <span className="source-marker">{s.marker}</span>
                      <span className="source-label">
                        {s.filename}
                        <span className="source-page">p. {s.page_number ?? "?"}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <RetrievalDebug retrieved={m.retrieved} timings={m.timings} />
          </article>
        )
      )}
      {pending && (
        <div className="answer is-pending" role="status">
          <span className="pending-bar" aria-hidden="true" />
          Searching your documents
        </div>
      )}
      <div ref={endRef} />
    </div>
  );
}
