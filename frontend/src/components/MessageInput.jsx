import { useState } from "react";

export default function MessageInput({ disabled, onSend }) {
  const [text, setText] = useState("");

  const handleSubmit = (e) => {
    e.preventDefault();
    const trimmed = text.trim();
    if (!trimmed || disabled) return;
    const ok = onSend(trimmed);
    if (ok) {
      setText("");
    }
  };

  return (
    <form className="message-input-bar" onSubmit={handleSubmit}>
      <input
        type="text"
        className="message-input"
        placeholder={
          disabled ? "Reconnecting to chat..." : "Type a message..."
        }
        value={text}
        onChange={(e) => setText(e.target.value)}
        maxLength={4000}
        disabled={disabled}
        aria-label="Message text"
      />
      <button
        type="submit"
        className="btn-send"
        disabled={disabled || !text.trim()}
      >
        Send
      </button>
    </form>
  );
}
