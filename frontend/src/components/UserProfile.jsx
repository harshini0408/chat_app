export default function UserProfile({ user, onLogout }) {
  if (!user) return null;

  return (
    <div className="user-profile">
      <div className="user-profile-info">
        <div className="avatar-wrap">
          <div className="avatar avatar-me">
            {user.name.charAt(0).toUpperCase()}
          </div>
          <span className="status-dot online" title="Online" />
        </div>
        <div className="user-profile-text">
          <div className="user-profile-name">{user.name}</div>
          <div className="user-profile-email">{user.email}</div>
        </div>
      </div>

      <button type="button" className="btn-logout" onClick={onLogout}>
        Logout
      </button>
    </div>
  );
}
