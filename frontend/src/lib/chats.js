/** State of the chat area. Each chat keeps its own messages and waiting flag, so
 * a response is filed under the chat that asked for it, whichever chat is on
 * screen when it arrives.
 *
 * Chats are keyed by conversation id once loaded from the server. A chat started
 * here keeps its temporary key, even after the server gives it an id. */

const chat = (conversationId = null, messages = []) => ({ conversationId, messages, pending: false });

export const initialChats = (key) => ({ activeKey: key, chats: { [key]: chat() } });

/** Key of the chat still waiting for an answer in this conversation, if any. */
export const findPending = ({ chats }, conversationId) =>
  Object.keys(chats).find((key) => chats[key].pending && chats[key].conversationId === conversationId);

/** Apply a change to one chat. Does nothing if that chat has since been deleted. */
function update(state, key, change) {
  const current = state.chats[key];
  if (!current) return state;
  return { ...state, chats: { ...state.chats, [key]: { ...current, ...change(current) } } };
}

const addMessage = (state, key, message, changes) =>
  update(state, key, (c) => ({ messages: [...c.messages, message], ...changes }));

export function chatsReducer(state, action) {
  switch (action.type) {
    case "started": // a blank chat
      return { activeKey: action.key, chats: { ...state.chats, [action.key]: chat() } };

    case "switched": // to a chat already held here
      return { ...state, activeKey: action.key };

    case "loaded": {
      // A waiting chat holds the only copy of its question: the server saves it
      // with the answer. So never replace one with what the server returned.
      const waiting = findPending(state, action.conversationId);
      if (waiting) return { ...state, activeKey: waiting };
      const loaded = chat(action.conversationId, action.messages);
      return { activeKey: action.conversationId, chats: { ...state.chats, [action.conversationId]: loaded } };
    }

    case "asked":
      return addMessage(state, action.key, action.message, { pending: true });

    case "answered":
      return addMessage(state, action.key, action.message, {
        pending: false,
        conversationId: action.conversationId,
      });

    case "failed":
      return addMessage(state, action.key, action.message, { pending: false });

    case "deleted": {
      const chats = Object.fromEntries(
        Object.entries(state.chats).filter(([, c]) => c.conversationId !== action.conversationId)
      );
      if (chats[state.activeKey]) return { ...state, chats };
      return { activeKey: action.blankKey, chats: { ...chats, [action.blankKey]: chat() } };
    }

    default:
      throw new Error(`Unknown chat action: ${action.type}`);
  }
}
