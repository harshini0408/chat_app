import ConversationList from "./ConversationList";
import UserProfile from "./UserProfile";
import UserSearch from "./UserSearch";

export default function Sidebar({
  user,
  conversations,
  selectedConversationId,
  loadingConversations,
  wsStatus,
  onSelectConversation,
  onSelectSearchUser,
  onLogout,
  hiddenOnMobile,
}) {
  return (
    <aside className={`sidebar ${hiddenOnMobile ? "mobile-hidden" : ""}`}>
      <header className="sidebar-header">
        <div className="brand">
          <span className="brand-title">ChatApp</span>
          <span
            className={`ws-pill ${wsStatus === "connected" ? "ws-on" : "ws-off"}`}
          >
            {wsStatus === "connected" ? "Connected" : "Reconnecting..."}
          </span>
        </div>
      </header>

      <UserSearch onSelectUser={onSelectSearchUser} />

      <div className="sidebar-section-label">Conversations</div>

      <ConversationList
        conversations={conversations}
        selectedId={selectedConversationId}
        currentUserId={user?.id}
        loading={loadingConversations}
        onSelect={onSelectConversation}
      />

      <UserProfile user={user} onLogout={onLogout} />
    </aside>
  );
}
