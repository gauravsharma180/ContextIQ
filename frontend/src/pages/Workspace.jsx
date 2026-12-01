import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { askQuestion, deleteConversation, getMessages, listConversations } from "../api/chat.js";
import { deleteDocument, getHealth, listDocuments, reindexDocument, uploadDocument } from "../api/documents.js";
import ChatThread from "../components/ChatThread.jsx";
import Composer from "../components/Composer.jsx";
import ConversationList from "../components/ConversationList.jsx";
import EvidencePanel from "../components/EvidencePanel.jsx";
import Library from "../components/Library.jsx";
import { chatsReducer, findPending, initialChats } from "../lib/chats.js";
import { pluralDocs, toAssistantMessage } from "../lib/format.js";

let localId = 0;
const nextKey = () => `local-${++localId}`;

export default function Workspace() {
  const [documents, setDocuments] = useState([]);
  const [selectedIds, setSelectedIds] = useState(() => new Set());
  const [uploads, setUploads] = useState([]);
  const [conversations, setConversations] = useState([]);
  const [chatState, dispatch] = useReducer(chatsReducer, undefined, () => initialChats(nextKey()));
  const { conversationId, messages, pending } = chatState.chats[chatState.activeKey]; // on screen
  const latestChats = useRef(chatState); // for code that resumes after an await
  const latestOpen = useRef(null); // the one chat load still allowed to change the screen
  const [activeSource, setActiveSource] = useState(null); // { messageId, marker }
  const [debug, setDebug] = useState(false);
  const [health, setHealth] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [drawerOpen, setDrawerOpen] = useState(false);

  useEffect(() => {
    latestChats.current = chatState;
  }, [chatState]);

  const refreshDocuments = useCallback(() => listDocuments().then(setDocuments), []);
  const refreshConversations = useCallback(() => listConversations().then(setConversations), []);

  useEffect(() => {
    Promise.all([refreshDocuments(), refreshConversations(), getHealth().then(setHealth)]).catch((err) =>
      setLoadError(err.detail || "Could not load your workspace.")
    );
  }, [refreshDocuments, refreshConversations]);

  // --- documents -------------------------------------------------------------
  const handleUpload = async (files) => {
    for (const file of files) {
      const key = nextKey();
      setUploads((u) => [...u, { key, name: file.name, status: "working" }]);
      try {
        const doc = await uploadDocument(file);
        setUploads((u) =>
          doc.duplicate
            ? u.map((x) => (x.key === key ? { ...x, status: "duplicate" } : x))
            : u.filter((x) => x.key !== key)
        );
        if (doc.duplicate) setTimeout(() => setUploads((u) => u.filter((x) => x.key !== key)), 4000);
      } catch (err) {
        setUploads((u) => u.map((x) => (x.key === key ? { ...x, status: "error", error: err.detail } : x)));
        setTimeout(() => setUploads((u) => u.filter((x) => x.key !== key)), 8000);
      }
      await refreshDocuments().catch(() => {});
    }
  };

  const handleDelete = async (id) => {
    try {
      await deleteDocument(id);
    } catch (err) {
      setLoadError(err.detail);
    }
    setSelectedIds((s) => {
      const next = new Set(s);
      next.delete(id);
      return next;
    });
    refreshDocuments().catch(() => {});
  };

  const handleReindex = async (id) => {
    try {
      await reindexDocument(id);
    } catch (err) {
      setLoadError(err.detail);
    }
    refreshDocuments().catch(() => {});
  };

  const toggleSelected = (id) =>
    setSelectedIds((s) => {
      const next = new Set(s);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });

  // --- conversations ---------------------------------------------------------
  const openConversation = async (id) => {
    setDrawerOpen(false);
    setActiveSource(null);
    const request = { id };
    latestOpen.current = request;
    const waiting = findPending(chatState, id);
    if (waiting) {
      dispatch({ type: "switched", key: waiting });
      return;
    }
    try {
      const data = await getMessages(id);
      if (latestOpen.current !== request) return; // the user has moved on
      dispatch({
        type: "loaded",
        conversationId: id,
        messages: data.messages.map((m) =>
          m.role === "user"
            ? { id: m.id, role: "user", content: m.content }
            : toAssistantMessage({ ...m, insufficient_evidence: m.insufficient_evidence })
        ),
      });
    } catch (err) {
      if (latestOpen.current === request) setLoadError(err.detail);
    }
  };

  const newConversation = () => {
    latestOpen.current = null;
    dispatch({ type: "started", key: nextKey() });
    setActiveSource(null);
    setDrawerOpen(false);
  };

  const removeConversation = async (id) => {
    try {
      await deleteConversation(id);
    } catch (err) {
      setLoadError(err.detail);
      if (err.status !== 404) return; // it still exists
    }
    if (latestOpen.current?.id === id) latestOpen.current = null;
    // The reducer decides from current state whether this chat is still on screen.
    dispatch({ type: "deleted", conversationId: id, blankKey: nextKey() });
    refreshConversations().catch(() => {});
  };

  // --- asking ----------------------------------------------------------------
  const handleAsk = async (question) => {
    // The user may be viewing another chat by the time the answer arrives.
    const key = chatState.activeKey;
    dispatch({ type: "asked", key, message: { id: nextKey(), role: "user", content: question } });
    try {
      const res = await askQuestion({
        question,
        conversationId,
        documentIds: [...selectedIds],
        debug,
      });
      dispatch({ type: "answered", key, conversationId: res.conversation_id, message: toAssistantMessage(res) });
      refreshConversations().catch(() => {});
    } catch (err) {
      const { activeKey, chats } = latestChats.current;
      if (chats[key] && key !== activeKey) {
        // The error is not visible there, and the question was never saved.
        setLoadError(`Your question "${question}" in another chat was not answered. ${err.detail}`);
      }
      dispatch({
        type: "failed",
        key,
        message: { id: nextKey(), role: "assistant", content: err.detail, error: true, sources: [], retrieved: null },
      });
    }
  };

  // --- derived ---------------------------------------------------------------
  const readyCount = documents.filter((d) => d.status === "ready").length;
  const scopeLabel =
    selectedIds.size === 0
      ? readyCount === 1
        ? "Searching 1 document"
        : `Searching all ${readyCount} documents`
      : `Searching ${selectedIds.size} of ${readyCount}`;

  const { source, sourceAnswer } = useMemo(() => {
    if (!activeSource) return { source: null, sourceAnswer: "" };
    const msg = messages.find((m) => m.id === activeSource.messageId);
    return {
      source: msg?.sources.find((s) => s.marker === activeSource.marker) ?? null,
      sourceAnswer: msg?.content ?? "",
    };
  }, [activeSource, messages]);

  const closeSource = useCallback(() => setActiveSource(null), []);

  const emptyState =
    readyCount === 0 ? (
      <div className="empty">
        <h1>Ask questions about your PDFs</h1>
        <p>
          Upload lecture notes, specs or reports in the library. Every answer points back to the page it came
          from, so you can check it.
        </p>
        <button type="button" className="button button-ghost only-mobile" onClick={() => setDrawerOpen(true)}>
          Open library
        </button>
      </div>
    ) : (
      <div className="empty">
        <h1>What do you want to find?</h1>
        <p>
          Ask in your own words. ContextIQ searches {pluralDocs(selectedIds.size || readyCount)} and answers only
          from what they say.
        </p>
      </div>
    );

  return (
    <div className={`workspace${source ? " has-evidence" : ""}`}>
      <header className="topbar">
        <button
          type="button"
          className="button button-ghost only-mobile"
          aria-expanded={drawerOpen}
          aria-controls="sidebar"
          onClick={() => setDrawerOpen((o) => !o)}
        >
          Library
        </button>
        <span className="wordmark">
          <img src="/favicon.svg" alt="" width="20" height="20" />
          ContextIQ
        </span>
        <span className="topbar-status">
          {health && !health.llm_configured && "Answer generation is off: set GEMINI_API_KEY on the backend."}
          {health?.llm_provider === "extractive" && "Extractive mode: answers quote passages, no LLM."}
        </span>
      </header>

      <nav id="sidebar" className={`sidebar${drawerOpen ? " is-open" : ""}`} aria-label="Library and conversations">
        <Library
          documents={documents}
          selectedIds={selectedIds}
          uploads={uploads}
          onToggle={toggleSelected}
          onClearSelection={() => setSelectedIds(new Set())}
          onUpload={handleUpload}
          onDelete={handleDelete}
          onReindex={handleReindex}
        />
        <ConversationList
          conversations={conversations}
          activeId={conversationId}
          onOpen={openConversation}
          onNew={newConversation}
          onDelete={removeConversation}
        />
      </nav>
      {drawerOpen && <div className="scrim only-mobile" onClick={() => setDrawerOpen(false)} />}

      <main className="main">
        {loadError && (
          <div className="banner" role="alert">
            <span>{loadError}</span>
            <button type="button" className="link-button" onClick={() => setLoadError(null)}>
              Dismiss
            </button>
          </div>
        )}
        <ChatThread
          messages={messages}
          pending={pending}
          activeSource={activeSource}
          onCite={(messageId, marker) => setActiveSource({ messageId, marker })}
          emptyState={emptyState}
        />
        <Composer
          disabled={readyCount === 0}
          disabledReason="Upload a PDF to start asking"
          busy={pending}
          scopeLabel={scopeLabel}
          debug={debug}
          onToggleDebug={() => setDebug((d) => !d)}
          onAsk={handleAsk}
        />
      </main>

      <EvidencePanel
        source={source}
        answer={sourceAnswer}
        documentExists={source ? documents.some((d) => d.id === source.document_id) : true}
        onClose={closeSource}
      />
    </div>
  );
}
