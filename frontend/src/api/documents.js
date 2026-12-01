import { request } from "./client.js";

export const listDocuments = () => request("/documents").then((d) => d.documents);

export function uploadDocument(file) {
  const form = new FormData();
  form.append("file", file);
  return request("/documents", { method: "POST", body: form });
}

export const deleteDocument = (id) => request(`/documents/${id}`, { method: "DELETE" });

export const reindexDocument = (id) => request(`/documents/${id}/reindex`, { method: "POST" });

export const getHealth = () => request("/health");
