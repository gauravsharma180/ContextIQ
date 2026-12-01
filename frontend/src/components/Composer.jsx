import { useState } from "react";

export default function Composer({ disabled, disabledReason, busy, scopeLabel, debug, onToggleDebug, onAsk }) {
  const [text, setText] = useState("");
  const canSend = !disabled && !busy && text.trim().length > 0;

  const submit = (e) => {
    e.preventDefault();
    if (!canSend) return;
    onAsk(text.trim());
    setText("");
  };

  return (
    <form className="composer" onSubmit={submit}>
      <label htmlFor="question" className="sr-only">
        Ask a question about your documents
      </label>
      <textarea
        id="question"
        rows={2}
        value={text}
        maxLength={2000}
        disabled={disabled}
        placeholder={disabled ? disabledReason : "Ask a question about your documents"}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
        }}
      />
      <div className="composer-row">
        <span className="composer-scope">{scopeLabel}</span>
        <label className="toggle">
          <input type="checkbox" checked={debug} onChange={onToggleDebug} />
          Show retrieved chunks
        </label>
        <button type="submit" className="button button-primary" disabled={!canSend}>
          {busy ? "Asking" : "Ask"}
        </button>
      </div>
    </form>
  );
}
