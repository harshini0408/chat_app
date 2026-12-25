import api from "./api";

// Identity is taken from the verified Firebase ID token (Authorization header).
// `name` is only a display-name hint used when the token has none.
export async function createSessionApi(name) {
  const { data } = await api.post("/api/auth/session", name ? { name } : {});
  return data.user;
}

export async function fetchMeApi() {
  const { data } = await api.get("/api/auth/me");
  return data;
}

export async function searchUsersApi(query) {
  const { data } = await api.get("/api/users/search", {
    params: { q: query },
  });
  return data;
}

export async function getUserApi(userId) {
  const { data } = await api.get(`/api/users/${userId}`);
  return data;
}

export async function listConversationsApi() {
  const { data } = await api.get("/api/conversations");
  return data;
}

export async function createConversationApi(otherUserId) {
  const { data } = await api.post("/api/conversations", {
    other_user_id: otherUserId,
  });
  return data;
}

export async function getConversationApi(conversationId) {
  const { data } = await api.get(`/api/conversations/${conversationId}`);
  return data;
}

export async function getMessagesApi(conversationId) {
  const { data } = await api.get(
    `/api/conversations/${conversationId}/messages`
  );
  return data;
}

export async function markConversationReadApi(conversationId) {
  const { data } = await api.post(`/api/conversations/${conversationId}/read`);
  return data;
}
