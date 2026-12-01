import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { remarkCitations } from "../lib/format.js";

/** Renders the answer as markdown; [n] markers become highlighter chips that
 * open the matching source in the evidence panel. */
export default function AnswerBody({ content, sources, activeMarker, onCite }) {
  const byMarker = new Map(sources.map((s) => [s.marker, s]));

  const components = {
    // Never load images: an answer is shaped by untrusted PDF text, and fetching
    // an image URL could send document contents to someone else's server.
    img({ alt }) {
      return alt ? <span>{alt}</span> : null;
    },
    a({ href, children, ...rest }) {
      const match = href?.match(/^#cite-(\d+)$/);
      if (!match) {
        return (
          <a href={href} target="_blank" rel="noreferrer" {...rest}>
            {children}
          </a>
        );
      }
      const marker = Number(match[1]);
      const source = byMarker.get(marker);
      if (!source) return <span className="cite-chip is-missing">{marker}</span>;
      return (
        <button
          type="button"
          className={`cite-chip${activeMarker === marker ? " is-active" : ""}`}
          onClick={() => onCite(marker)}
          aria-label={`Source ${marker}: ${source.filename}, page ${source.page_number}`}
          title={`${source.filename}, p. ${source.page_number}`}
        >
          {marker}
        </button>
      );
    },
  };

  return (
    <div className="answer-body">
      <ReactMarkdown remarkPlugins={[remarkGfm, remarkCitations]} components={components}>
        {content}
      </ReactMarkdown>
    </div>
  );
}
