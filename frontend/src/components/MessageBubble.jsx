function formatMessageTime(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export default function MessageBubble({ message, isMine }) {
  return (
    <div className={`message-row ${isMine ? "mine" : "theirs"}`}>
      <div className={`message-bubble ${isMine ? "mine" : "theirs"}`}>
        <div className="message-text">{message.message}</div>
        <div className="message-meta">
          <span className="message-time">
            {formatMessageTime(message.timestamp)}
          </span>
          {isMine && (
            <span
              className={`read-tick ${message.is_read ? "read" : ""}`}
              title={message.is_read ? "Read" : "Sent"}
            >
              {message.is_read ? "✓✓" : "✓"}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
