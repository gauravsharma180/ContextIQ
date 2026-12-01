import { useRef, useState } from "react";
import { formatBytes } from "../lib/format.js";

export default function Library({
  documents,
  selectedIds,
  uploads,
  onToggle,
  onClearSelection,
  onUpload,
  onDelete,
  onReindex,
}) {
  const inputRef = useRef(null);
  const [dragging, setDragging] = useState(false);
  const [confirmId, setConfirmId] = useState(null);

  const handleFiles = (fileList) => {
    const files = Array.from(fileList || []);
    if (files.length) onUpload(files);
  };

  return (
    <section className="library" aria-labelledby="library-heading">
      <div className="library-head">
        <h2 id="library-heading">Library</h2>
        {selectedIds.size > 0 && (
          <button type="button" className="link-button" onClick={onClearSelection}>
            Search all
          </button>
        )}
      </div>

      <div
        className={`dropzone${dragging ? " is-dragging" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFiles(e.dataTransfer.files);
        }}
      >
        <button type="button" className="button button-primary" onClick={() => inputRef.current?.click()}>
          Upload PDF
        </button>
        <span className="dropzone-hint">or drop files here. Text-based PDFs, up to 10 MB.</span>
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf,.pdf"
          multiple
          hidden
          onChange={(e) => {
            handleFiles(e.target.files);
            e.target.value = "";
          }}
        />
      </div>

      {uploads.length > 0 && (
        <ul className="upload-list" aria-live="polite">
          {uploads.map((u) => (
            <li key={u.key} className={`upload-item is-${u.status}`}>
              <span className="upload-name">{u.name}</span>
              <span className="upload-status">
                {u.status === "working" && "Reading and indexing"}
                {u.status === "error" && u.error}
                {u.status === "duplicate" && "Already in your library"}
              </span>
            </li>
          ))}
        </ul>
      )}

      {documents.length > 1 && (
        <p className="scope-line">Tick documents to limit the search. None ticked searches all.</p>
      )}

      <ul className="doc-list">
        {documents.map((doc) => {
          const checked = selectedIds.has(doc.id);
          const disabled = doc.status !== "ready";
          return (
            <li key={doc.id} className={`doc-item${checked ? " is-selected" : ""}`}>
              <label className="doc-check">
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={disabled}
                  onChange={() => onToggle(doc.id)}
                />
                <span className="doc-text">
                  <span className="doc-name" title={doc.filename}>
                    {doc.filename}
                  </span>
                  <span className="doc-meta">
                    {doc.status === "ready" &&
                      `${doc.page_count} pages, ${doc.chunk_count} passages, ${formatBytes(doc.size_bytes)}`}
                    {doc.status === "processing" && "Indexing"}
                    {doc.status === "failed" && (doc.error || "Indexing failed")}
                  </span>
                </span>
              </label>
              {confirmId === doc.id ? (
                <span className="doc-confirm">
                  <button
                    type="button"
                    className="link-button danger"
                    onClick={() => {
                      setConfirmId(null);
                      onDelete(doc.id);
                    }}
                  >
                    Delete
                  </button>
                  <button type="button" className="link-button" onClick={() => setConfirmId(null)}>
                    Keep
                  </button>
                </span>
              ) : (
                <span className="doc-actions">
                  {doc.status === "failed" && (
                    <button type="button" className="link-button" onClick={() => onReindex(doc.id)}>
                      Retry
                    </button>
                  )}
                  <button
                    type="button"
                    className="icon-button"
                    aria-label={`Delete ${doc.filename}`}
                    onClick={() => setConfirmId(doc.id)}
                  >
                    <svg viewBox="0 0 16 16" aria-hidden="true">
                      <path d="M4 4l8 8M12 4l-8 8" />
                    </svg>
                  </button>
                </span>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
