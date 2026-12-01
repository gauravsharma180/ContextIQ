import { relativeTime } from "../lib/format.js";

export default function ConversationList({ conversations, activeId, onOpen, onNew, onDelete }) {
  return (
    <section className="conversations" aria-labelledby="conv-heading">
      <div className="library-head">
        <h2 id="conv-heading">Conversations</h2>
        <button type="button" className="link-button" onClick={onNew}>
          New
        </button>
      </div>
      {conversations.length === 0 ? (
        <p className="muted small">Your questions and answers are saved here.</p>
      ) : (
        <ul className="conv-list">
          {conversations.map((c) => (
            <li key={c.id} className={c.id === activeId ? "is-active" : undefined}>
              <button type="button" className="conv-open" onClick={() => onOpen(c.id)}>
                <span className="conv-title">{c.title}</span>
                <span className="conv-meta">{relativeTime(c.updated_at)}</span>
              </button>
              <button
                type="button"
                className="icon-button"
                aria-label={`Delete conversation ${c.title}`}
                onClick={() => onDelete(c.id)}
              >
                <svg viewBox="0 0 16 16" aria-hidden="true">
                  <path d="M4 4l8 8M12 4l-8 8" />
                </svg>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
