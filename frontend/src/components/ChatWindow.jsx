import { useEffect, useRef } from "react";
import MessageBubble from "./MessageBubble";
import MessageInput from "./MessageInput";

function formatLastSeen(iso) {
  if (!iso) return "Offline";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "Offline";
  return `Last seen ${date.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  })}`;
}

export default function ChatWindow({
  conversation,
  messages,
  currentUserId,
  loadingMessages,
  wsConnected,
  onSendMessage,
  onBackMobile,
  hiddenOnMobile,
}) {
  const bottomRef = useRef(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "auto" });
  }, [conversation?.id, messages.length]);

  if (!conversation) {
    return (
      <main className={`chat-window empty ${hiddenOnMobile ? "mobile-hidden" : ""}`}>
        <div className="chat-empty-state">
          <h2>Welcome to ChatApp</h2>
          <p>Select a conversation or search for someone to start chatting.</p>
        </div>
      </main>
    );
  }

  return (
    <main className={`chat-window ${hiddenOnMobile ? "mobile-hidden" : ""}`}>
      <header className="chat-header">
        <button
          type="button"
          className="btn-back-mobile"
          onClick={onBackMobile}
          aria-label="Back to conversations"
        >
          &larr;
        </button>

        <div className="avatar-wrap">
          <div className="avatar">
            {conversation.other_user_name.charAt(0).toUpperCase()}
          </div>
          <span
            className={`status-dot ${
              conversation.other_user_online ? "online" : "offline"
            }`}
          />
        </div>

        <div className="chat-header-info">
          <div className="chat-header-name">{conversation.other_user_name}</div>
          <div className="chat-header-status">
            {conversation.other_user_online
              ? "Online"
              : formatLastSeen(conversation.other_user_last_seen)}
          </div>
        </div>
      </header>

      <div className="message-list">
        {loadingMessages ? (
          <div className="chat-status-note">Loading messages...</div>
        ) : messages.length === 0 ? (
          <div className="chat-status-note">
            No messages yet. Say hello to {conversation.other_user_name}!
          </div>
        ) : (
          messages.map((msg) => (
            <MessageBubble
              key={msg.id}
              message={msg}
              isMine={msg.sender_id === currentUserId}
            />
          ))
        )}
        <div ref={bottomRef} />
      </div>

      <MessageInput disabled={!wsConnected} onSend={onSendMessage} />
    </main>
  );
}
