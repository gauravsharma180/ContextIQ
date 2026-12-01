// @vitest-environment jsdom
/** Switching chats while requests are in flight. The API is faked, and each
 * answer arrives only when the test says so. */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as chatApi from "../api/chat.js";
import * as documentsApi from "../api/documents.js";
import Workspace from "./Workspace.jsx";

vi.mock("../api/chat.js");
vi.mock("../api/documents.js");

Element.prototype.scrollIntoView = () => {}; // not implemented by jsdom

function deferred() {
  let resolve, reject;
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

let saved; // conversation id -> { title, messages }, as the server stores them
let asks; // every askQuestion call, still unanswered until a test settles it

const message = (id, role, content) => ({ id, role, content, insufficient_evidence: false, sources: [] });
const history = (id) => ({ conversation_id: id, title: saved[id].title, messages: [...saved[id].messages] });

beforeEach(() => {
  vi.resetAllMocks();
  saved = {
    alpha: { title: "Alpha chat", messages: [message("a1", "user", "alpha question"), message("a2", "assistant", "alpha answer")] },
    beta: { title: "Beta chat", messages: [message("b1", "user", "beta question"), message("b2", "assistant", "beta answer")] },
  };
  asks = [];
  documentsApi.listDocuments.mockResolvedValue([
    { id: "d1", filename: "a.pdf", status: "ready", page_count: 1, chunk_count: 1, size_bytes: 10 },
  ]);
  documentsApi.getHealth.mockResolvedValue({ llm_configured: true, llm_provider: "gemini" });
  chatApi.listConversations.mockImplementation(async () =>
    Object.entries(saved).map(([id, c]) => ({ id, title: c.title, updated_at: new Date().toISOString() }))
  );
  chatApi.getMessages.mockImplementation(async (id) => history(id));
  chatApi.deleteConversation.mockImplementation(async (id) => {
    delete saved[id];
  });
  chatApi.askQuestion.mockImplementation((args) => {
    const call = { args, ...deferred() };
    asks.push(call);
    return call.promise;
  });
});

afterEach(cleanup);

// --- actions -------------------------------------------------------------------
const settle = (fn = () => {}) => act(async () => fn());

async function start() {
  render(createElement(Workspace));
  await screen.findByRole("button", { name: /^Alpha chat/ });
  await settle();
}

async function click(name) {
  fireEvent.click(screen.getByRole("button", { name }));
  await settle();
}
const open = (title) => click(new RegExp(`^${title}`));
const startNewChat = () => click("New");
const deleteChat = (title) => click(`Delete conversation ${title}`);

async function ask(question) {
  fireEvent.change(composer(), { target: { value: question } });
  await click("Ask");
}

/** The server answers one call, saving both messages as the real API does. */
async function answer(call, text) {
  const id = call.args.conversationId ?? `created-${asks.indexOf(call)}`;
  saved[id] ??= { title: `${call.args.question} chat`, messages: [] };
  const n = saved[id].messages.length;
  saved[id].messages.push(message(`${id}-${n}`, "user", call.args.question), message(`${id}-${n + 1}`, "assistant", text));
  await settle(() =>
    call.resolve({ conversation_id: id, message_id: `${id}-${n + 1}`, answer: text, insufficient_evidence: false, sources: [] })
  );
  return id;
}

const fail = (call, detail) => settle(() => call.reject({ status: 503, detail }));

// --- what is on screen ---------------------------------------------------------
const composer = () => screen.getByRole("textbox");
const thread = () => document.querySelector(".thread").textContent;
const occurrences = (text) => thread().split(text).length - 1;
const isWaiting = () => thread().includes("Searching your documents");
const highlighted = () => document.querySelector(".conv-list li.is-active .conv-title")?.textContent ?? null;
const banner = () => screen.queryByRole("alert")?.textContent ?? "";

describe("asking without switching", () => {
  it("shows the answer and sends follow-ups to the conversation it created", async () => {
    await start();
    await ask("first");
    expect(isWaiting()).toBe(true);
    const id = await answer(asks[0], "first reply");
    expect(thread()).toContain("first reply");
    expect(isWaiting()).toBe(false);
    expect(highlighted()).toBe("first chat");

    await ask("second");
    expect(asks[1].args.conversationId).toBe(id);
  });

  it("shows a failure in the chat that asked", async () => {
    await start();
    await open("Alpha chat");
    await ask("more");
    await fail(asks[0], "The language model request failed.");
    expect(thread()).toContain("The language model request failed.");
    expect(isWaiting()).toBe(false);
  });
});

describe("switching chats while waiting for an answer", () => {
  it("keeps the answer out of the chat now on screen", async () => {
    await start();
    await open("Alpha chat");
    await ask("slow one");
    await open("Beta chat");
    expect(isWaiting()).toBe(false);

    await answer(asks[0], "late reply");

    expect(thread()).toContain("beta answer");
    expect(thread()).not.toContain("late reply");
    expect(highlighted()).toBe("Beta chat");
    await ask("follow-up");
    expect(asks[1].args.conversationId).toBe("beta");
  });

  it("keeps the answer out of a chat started with New", async () => {
    await start();
    await open("Alpha chat");
    await ask("slow one");
    await startNewChat();

    await answer(asks[0], "late reply");

    expect(thread()).not.toContain("late reply");
    expect(highlighted()).toBe(null);
    await ask("fresh");
    expect(asks[1].args.conversationId).toBe(null);
  });

  it("does not jump back when the waiting chat was brand new", async () => {
    await start();
    await ask("brand new");
    await open("Beta chat");

    await answer(asks[0], "late reply");

    expect(thread()).not.toContain("late reply");
    expect(highlighted()).toBe("Beta chat");
    await open("brand new chat"); // it is in the list, with its answer
    expect(thread()).toContain("late reply");
  });

  it("reports a failure without putting it in the other chat", async () => {
    await start();
    await open("Alpha chat");
    await ask("doomed question");
    await open("Beta chat");

    await fail(asks[0], "The language model request failed.");

    expect(thread()).not.toContain("The language model request failed.");
    expect(banner()).toContain("doomed question");
    expect(banner()).toContain("The language model request failed.");
  });

  it("lets another chat ask, and files each answer under its own chat", async () => {
    await start();
    await open("Alpha chat");
    await ask("for alpha");
    await open("Beta chat");
    await ask("for beta");
    expect(asks.map((a) => a.args.conversationId)).toEqual(["alpha", "beta"]);

    await answer(asks[0], "reply to alpha");
    expect(isWaiting()).toBe(true); // beta is still waiting
    expect(thread()).not.toContain("reply to alpha");

    await answer(asks[1], "reply to beta");
    expect(thread()).toContain("reply to beta");
    expect(thread()).not.toContain("reply to alpha");
    await open("Alpha chat");
    expect(thread()).toContain("reply to alpha");
    expect(thread()).not.toContain("reply to beta");
  });
});

describe("returning to a chat that is still waiting", () => {
  it("still shows the question, then the answer exactly once", async () => {
    await start();
    await open("Alpha chat");
    await ask("slow one");
    await open("Beta chat");
    await open("Alpha chat");

    expect(thread()).toContain("alpha answer");
    expect(occurrences("slow one")).toBe(1);
    expect(isWaiting()).toBe(true);
    fireEvent.change(composer(), { target: { value: "too soon" } });
    expect(screen.getByRole("button", { name: "Asking" }).disabled).toBe(true);

    await answer(asks[0], "late reply");
    expect(occurrences("slow one")).toBe(1);
    expect(occurrences("late reply")).toBe(1);
    expect(isWaiting()).toBe(false);
  });

  it("works for a follow-up in a chat created in this session", async () => {
    await start();
    await ask("created here");
    await answer(asks[0], "first reply");
    await ask("slow follow-up");
    await open("Beta chat");
    await open("created here chat");

    expect(thread()).toContain("slow follow-up");
    expect(isWaiting()).toBe(true);
    await answer(asks[1], "second reply");
    expect(occurrences("second reply")).toBe(1);
  });

  it("is not overwritten by a reload that finishes after the question was asked", async () => {
    await start();
    await open("Alpha chat");
    const reload = deferred();
    chatApi.getMessages.mockReturnValueOnce(reload.promise);
    const before = history("alpha");
    await open("Alpha chat");
    await ask("asked during reload");

    await settle(() => reload.resolve(before));

    expect(thread()).toContain("asked during reload");
    expect(isWaiting()).toBe(true);
  });
});

describe("slow chat loads", () => {
  async function openSlowly(title) {
    const load = deferred();
    chatApi.getMessages.mockReturnValueOnce(load.promise);
    await open(title);
    return load;
  }

  it("shows the chat clicked last, not the one that loads last", async () => {
    await start();
    const slow = await openSlowly("Alpha chat");
    await open("Beta chat");

    await settle(() => slow.resolve(history("alpha")));

    expect(thread()).toContain("beta answer");
    expect(highlighted()).toBe("Beta chat");
  });

  it("stays on a new chat if New is clicked during the load", async () => {
    await start();
    const slow = await openSlowly("Alpha chat");
    await startNewChat();

    await settle(() => slow.resolve(history("alpha")));

    expect(thread()).not.toContain("alpha answer");
    expect(highlighted()).toBe(null);
  });

  it("ignores the error from a load the user has moved on from", async () => {
    await start();
    const slow = await openSlowly("Alpha chat");
    await open("Beta chat");

    await settle(() => slow.reject({ status: 500, detail: "Could not load Alpha." }));

    expect(banner()).toBe("");
  });

  it("does not bring back a chat deleted during its load", async () => {
    await start();
    const slow = await openSlowly("Alpha chat");
    const before = history("alpha");
    await deleteChat("Alpha chat");

    await settle(() => slow.resolve(before));

    expect(thread()).not.toContain("alpha answer");
  });
});

describe("deleting chats", () => {
  it("clears the screen and drops the late answer when the waiting chat is deleted", async () => {
    await start();
    await open("Alpha chat");
    await ask("slow one");
    await deleteChat("Alpha chat");
    expect(thread()).not.toContain("alpha answer");

    await settle(() =>
      asks[0].resolve({ conversation_id: "alpha", message_id: "x", answer: "late reply", sources: [] })
    );

    expect(thread()).not.toContain("late reply");
    expect(highlighted()).toBe(null);
  });

  it("does not report a failure for a chat the user deleted", async () => {
    await start();
    await open("Alpha chat");
    await ask("slow one");
    await deleteChat("Alpha chat");

    await fail(asks[0], "Internal server error.");

    expect(banner()).toBe("");
  });

  it("leaves the screen alone if the user moved on before the delete finished", async () => {
    await start();
    await open("Alpha chat");
    const removal = deferred();
    chatApi.deleteConversation.mockReturnValueOnce(removal.promise);
    await deleteChat("Alpha chat");
    await open("Beta chat");

    await settle(() => removal.resolve());

    expect(thread()).toContain("beta answer");
    expect(highlighted()).toBe("Beta chat");
  });

  it("keeps the chat on screen if the delete fails", async () => {
    await start();
    await open("Alpha chat");
    chatApi.deleteConversation.mockRejectedValueOnce({ status: 500, detail: "Could not delete." });

    await deleteChat("Alpha chat");

    expect(thread()).toContain("alpha answer");
    expect(banner()).toContain("Could not delete.");
  });

  it("clears the screen if the chat was already deleted elsewhere", async () => {
    await start();
    await open("Alpha chat");
    chatApi.deleteConversation.mockRejectedValueOnce({ status: 404, detail: "Conversation not found." });

    await deleteChat("Alpha chat");

    expect(thread()).not.toContain("alpha answer");
  });
});
