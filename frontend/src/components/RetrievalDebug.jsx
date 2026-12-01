/** Developer view: every chunk the vector search returned, with cosine distance.
 * Distance is a similarity measure, not a confidence score. */
export default function RetrievalDebug({ retrieved, timings }) {
  if (!retrieved) return null;
  return (
    <details className="retrieval-debug">
      <summary>
        Retrieved {retrieved.length} {retrieved.length === 1 ? "chunk" : "chunks"}
        {timings?.retrieval != null && ` in ${timings.retrieval} ms`}
        {timings?.generation != null && `, answer in ${timings.generation} ms`}
      </summary>
      {retrieved.length === 0 ? (
        <p className="muted small">The search returned nothing for the current document selection.</p>
      ) : (
        <ol className="debug-list">
          {retrieved.map((r) => (
            <li key={r.chunk_id} className={r.used_as_evidence ? undefined : "is-rejected"}>
              <div className="debug-row">
                <span className="debug-where">
                  {r.filename}, p. {r.page_number}
                </span>
                <span className="debug-distance">
                  <span className="distance-bar" aria-hidden="true">
                    <span style={{ width: `${Math.max(0, (1 - r.distance / 2) * 100)}%` }} />
                  </span>
                  distance {r.distance.toFixed(3)}
                  {!r.used_as_evidence && ", below threshold"}
                </span>
              </div>
              <p className="debug-text">{r.text}</p>
              <code className="debug-id">{r.chunk_id}</code>
            </li>
          ))}
        </ol>
      )}
    </details>
  );
}
