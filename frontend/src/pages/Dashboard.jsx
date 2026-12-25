import { useCallback, useEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import ChatWindow from "../components/ChatWindow";
import Sidebar from "../components/Sidebar";
import { useAuth } from "../context/AuthContext";
import { getErrorMessage, getIdToken } from "../services/api";
import {
  createConversationApi,
  getConversationApi,
  getMessagesApi,
  listConversationsApi,
  markConversationReadApi,
} from "../services/auth";
import {
  consumePendingConversationId,
  onNotificationOpen,
} from "../services/notifications";
import { ChatWebSocket } from "../services/websocket";
import "../styles/chat.css";

function normalizeWsMessage(event) {
  return {
    id: event.message_id,
    conversation_id: event.conversation_id,
    sender_id: event.sender_id,
    sender_name: event.sender_name || null,
    receiver_id: event.receiver_id,
    message: event.message,
    timestamp: event.timestamp,
    is_read: Boolean(event.is_read),
  };
}

function sortConversations(list) {
  return [...list].sort(
    (a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime()
  );
}

export default function Dashboard() {
  const { user, logout } = useAuth();
  const { conversationId: routeConversationId } = useParams();
  const [searchParams] = useSearchParams();
  const queryConversationId = searchParams.get("conversation");
  const [conversations, setConversations] = useState([]);
  const [loadingConversations, setLoadingConversations] = useState(true);
  const [selectedConversationId, setSelectedConversationId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [wsStatus, setWsStatus] = useState("disconnected");
  const [errorBanner, setErrorBanner] = useState("");
  const [isPageHidden, setIsPageHidden] = useState(() =>
    typeof document !== "undefined" ? document.visibilityState === "hidden" : false
  );

  const wsRef = useRef(null);
  const selectedIdRef = useRef(null);
  selectedIdRef.current = selectedConversationId;
  const conversationsRef = useRef([]);
  conversationsRef.current = conversations;
  const handledDeepLinkRef = useRef(null);

  const selectedConversation =
    conversations.find((c) => c.id === selectedConversationId) || null;

  const loadConversations = useCallback(async () => {
    setLoadingConversations(true);
    try {
      const data = await listConversationsApi();
      setConversations(sortConversations(data));
    } catch (err) {
      setErrorBanner(getErrorMessage(err, "Failed to load conversations."));
    } finally {
      setLoadingConversations(false);
    }
  }, []);

  useEffect(() => {
    loadConversations();
  }, [loadConversations]);

  const openConversation = useCallback(async (conv) => {
    setSelectedConversationId(conv.id);
    setLoadingMessages(true);
    setErrorBanner("");
    try {
      const history = await getMessagesApi(conv.id);
      setMessages(history);

      if (conv.unread_count > 0) {
        setConversations((prev) =>
          prev.map((c) => (c.id === conv.id ? { ...c, unread_count: 0 } : c))
        );
        if (wsRef.current && wsRef.current.send({ type: "mark_read", conversation_id: conv.id })) {
          // Sent via WebSocket
        } else {
          await markConversationReadApi(conv.id);
        }
      }
    } catch (err) {
      setErrorBanner(getErrorMessage(err, "Failed to load messages."));
    } finally {
      setLoadingMessages(false);
    }
  }, []);

  const openConversationById = useCallback(
    async (targetId) => {
      if (!targetId) return;
      const existing = conversationsRef.current.find((c) => c.id === targetId);
      if (existing) {
        await openConversation(existing);
        return;
      }
      setErrorBanner("");
      try {
        const conv = await getConversationApi(targetId);
        setConversations((prev) => {
          if (prev.some((c) => c.id === conv.id)) {
            return sortConversations(
              prev.map((c) => (c.id === conv.id ? conv : c))
            );
          }
          return sortConversations([conv, ...prev]);
        });
        await openConversation(conv);
      } catch (err) {
        setErrorBanner(getErrorMessage(err, "Could not open conversation."));
      }
    },
    [openConversation]
  );

  useEffect(() => {
    const handleVisibility = () => {
      setIsPageHidden(document.visibilityState === "hidden");
    };
    document.addEventListener("visibilitychange", handleVisibility);
    return () => {
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, []);

  useEffect(() => {
    if (wsStatus !== "connected" || !wsRef.current) return;
    wsRef.current.send({
      type: "set_active_conversation",
      conversation_id: isPageHidden ? null : selectedConversationId,
    });
  }, [wsStatus, selectedConversationId, isPageHidden]);

  useEffect(() => {
    const unsub = onNotificationOpen((convId) => {
      openConversationById(convId);
    });
    const pendingId = consumePendingConversationId();
    if (pendingId && user?.id) {
      openConversationById(pendingId);
    }
    return unsub;
  }, [openConversationById, user?.id]);

  useEffect(() => {
    const targetId = routeConversationId || queryConversationId;
    if (!targetId || !user?.id) return;
    if (handledDeepLinkRef.current === targetId) return;
    handledDeepLinkRef.current = targetId;
    openConversationById(targetId);
  }, [routeConversationId, queryConversationId, user?.id, openConversationById]);

  const handleSelectSearchUser = async (targetUser) => {
    setErrorBanner("");
    try {
      const conv = await createConversationApi(targetUser.id);
      setConversations((prev) => {
        const exists = prev.some((c) => c.id === conv.id);
        if (exists) {
          return sortConversations(
            prev.map((c) => (c.id === conv.id ? conv : c))
          );
        }
        return sortConversations([conv, ...prev]);
      });
      await openConversation(conv);
    } catch (err) {
      setErrorBanner(getErrorMessage(err, "Could not open conversation."));
    }
  };

  useEffect(() => {
    if (!user?.id) return;
    const ws = new ChatWebSocket(() => getIdToken());
    wsRef.current = ws;

    const unsubStatus = ws.onStatusChange((status) => {
      setWsStatus(status);
    });

    const unsubMsg = ws.onMessage(async (event) => {
      if (event.type === "new_message" || event.type === "message_ack") {
        const msg = normalizeWsMessage(event);
        const isActive = selectedIdRef.current === msg.conversation_id;

        if (isActive) {
          setMessages((prev) => {
            if (prev.some((m) => m.id === msg.id)) {
              return prev;
            }
            return [...prev, msg];
          });

          if (
            event.type === "new_message" &&
            msg.sender_id !== user?.id
          ) {
            ws.send({ type: "mark_read", conversation_id: msg.conversation_id });
          }
        }

        let foundInList = false;
        setConversations((prev) => {
          const updated = prev.map((c) => {
            if (c.id !== msg.conversation_id) return c;
            foundInList = true;
            const shouldIncrementUnread =
              !isActive && msg.sender_id !== user?.id;
            return {
              ...c,
              last_message: {
                message_id: msg.id,
                sender_id: msg.sender_id,
                text: msg.message,
                timestamp: msg.timestamp,
              },
              updated_at: msg.timestamp,
              unread_count: isActive
                ? 0
                : shouldIncrementUnread
                ? (c.unread_count || 0) + 1
                : c.unread_count || 0,
            };
          });
          return sortConversations(updated);
        });

        if (!foundInList) {
          try {
            const newConv = await getConversationApi(msg.conversation_id);
            setConversations((prev) => {
              if (prev.some((c) => c.id === newConv.id)) return prev;
              return sortConversations([newConv, ...prev]);
            });
          } catch {
            // Ignore transient fetch error
          }
        }
        return;
      }

      if (event.type === "online_status") {
        setConversations((prev) =>
          prev.map((c) =>
            c.other_user_id === event.user_id
              ? {
                  ...c,
                  other_user_online: event.is_online,
                  other_user_last_seen:
                    event.last_seen ?? c.other_user_last_seen,
                }
              : c
          )
        );
        return;
      }

      if (event.type === "messages_read") {
        if (selectedIdRef.current === event.conversation_id) {
          setMessages((prev) =>
            prev.map((m) =>
              m.sender_id === user?.id ? { ...m, is_read: true } : m
            )
          );
        }
        return;
      }

      if (event.type === "error") {
        setErrorBanner(event.detail || "WebSocket error");
      }
    });

    ws.connect();

    return () => {
      unsubStatus();
      unsubMsg();
      ws.disconnect();
      wsRef.current = null;
    };
  }, [user?.id]);

  const handleSendMessage = (text) => {
    if (!selectedConversationId || !wsRef.current) return false;
    return wsRef.current.send({
      type: "send_message",
      conversation_id: selectedConversationId,
      message: text,
    });
  };

  const handleLogout = () => {
    if (wsRef.current) {
      wsRef.current.disconnect();
    }
    logout();
  };

  return (
    <div className="dashboard-shell">
      {errorBanner && (
        <div className="top-error-banner">
          <span>{errorBanner}</span>
          <button
            type="button"
            onClick={() => setErrorBanner("")}
            aria-label="Dismiss error"
          >
            &times;
          </button>
        </div>
      )}

      <div className="dashboard-layout">
        <Sidebar
          user={user}
          conversations={conversations}
          selectedConversationId={selectedConversationId}
          loadingConversations={loadingConversations}
          wsStatus={wsStatus}
          onSelectConversation={openConversation}
          onSelectSearchUser={handleSelectSearchUser}
          onLogout={handleLogout}
          hiddenOnMobile={Boolean(selectedConversationId)}
        />

        <ChatWindow
          conversation={selectedConversation}
          messages={messages}
          currentUserId={user?.id}
          loadingMessages={loadingMessages}
          wsConnected={wsStatus === "connected"}
          onSendMessage={handleSendMessage}
          onBackMobile={() => setSelectedConversationId(null)}
          hiddenOnMobile={!selectedConversationId}
        />
      </div>
    </div>
  );
}
