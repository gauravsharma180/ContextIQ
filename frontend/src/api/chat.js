import { request } from "./client.js";

export const askQuestion = ({ question, conversationId, documentIds, topK, debug }) =>
  request("/chat/ask", {
    method: "POST",
    body: {
      question,
      conversation_id: conversationId ?? null,
      document_ids: documentIds ?? [],
      top_k: topK ?? null,
      debug: Boolean(debug),
    },
  });

export const listConversations = () => request("/conversations").then((d) => d.conversations);

export const getMessages = (conversationId) => request(`/conversations/${conversationId}/messages`);

export const deleteConversation = (id) => request(`/conversations/${id}`, { method: "DELETE" });
