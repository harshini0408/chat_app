function formatTime(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const now = new Date();
  const sameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate();

  if (sameDay) {
    return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }
  return date.toLocaleDateString([], { month: "short", day: "numeric" });
}

export default function ConversationList({
  conversations,
  selectedId,
  currentUserId,
  loading,
  onSelect,
}) {
  if (loading) {
    return <div className="sidebar-empty">Loading conversations...</div>;
  }

  if (conversations.length === 0) {
    return (
      <div className="sidebar-empty">
        No conversations yet. Search for a user above to start chatting.
      </div>
    );
  }

  return (
    <div className="conversation-list">
      {conversations.map((conv) => {
        const isActive = conv.id === selectedId;
        const last = conv.last_message;
        const previewPrefix =
          last && last.sender_id === currentUserId ? "You: " : "";
        const previewText = last ? `${previewPrefix}${last.text}` : "No messages yet";
        const previewTime = last ? formatTime(last.timestamp) : formatTime(conv.updated_at);

        return (
          <button
            key={conv.id}
            type="button"
            className={`conversation-item ${isActive ? "active" : ""}`}
            onClick={() => onSelect(conv)}
          >
            <div className="avatar-wrap">
              <div className="avatar">
                {conv.other_user_name.charAt(0).toUpperCase()}
              </div>
              <span
                className={`status-dot ${
                  conv.other_user_online ? "online" : "offline"
                }`}
                title={conv.other_user_online ? "Online" : "Offline"}
              />
            </div>

            <div className="conversation-body">
              <div className="conversation-top">
                <span className="conversation-name">{conv.other_user_name}</span>
                <span className="conversation-time">{previewTime}</span>
              </div>
              <div className="conversation-bottom">
                <span className="conversation-preview">{previewText}</span>
                {conv.unread_count > 0 && (
                  <span className="unread-badge">{conv.unread_count}</span>
                )}
              </div>
            </div>
          </button>
        );
      })}
    </div>
  );
}
