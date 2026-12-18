import { useEffect, useState } from "react";
import { getErrorMessage } from "../services/api";
import { searchUsersApi } from "../services/auth";

export default function UserSearch({ onSelectUser }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState([]);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setResults([]);
      setSearching(false);
      setError("");
      return;
    }

    let cancelled = false;
    setSearching(true);
    setError("");

    const timer = setTimeout(async () => {
      try {
        const users = await searchUsersApi(trimmed);
        if (!cancelled) {
          setResults(users);
        }
      } catch (err) {
        if (!cancelled) {
          setError(getErrorMessage(err, "Search failed"));
        }
      } finally {
        if (!cancelled) {
          setSearching(false);
        }
      }
    }, 250);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [query]);

  const handlePick = (user) => {
    setQuery("");
    setResults([]);
    setError("");
    onSelectUser(user);
  };

  const hasQuery = query.trim().length > 0;

  return (
    <div className="user-search">
      <div className="search-input-wrap">
        <input
          type="text"
          className="search-input"
          placeholder="Search users by name or email..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          aria-label="Search users"
        />
        {hasQuery && (
          <button
            type="button"
            className="search-clear"
            onClick={() => setQuery("")}
            aria-label="Clear search"
          >
            &times;
          </button>
        )}
      </div>

      {hasQuery && (
        <div className="search-results">
          {searching && <div className="search-status">Searching...</div>}
          {!searching && error && (
            <div className="search-status error-text">{error}</div>
          )}
          {!searching && !error && results.length === 0 && (
            <div className="search-status">No matching users found.</div>
          )}
          {!searching &&
            !error &&
            results.map((u) => (
              <button
                key={u.id}
                type="button"
                className="search-result-item"
                onClick={() => handlePick(u)}
              >
                <div className="avatar-wrap">
                  <div className="avatar">{u.name.charAt(0).toUpperCase()}</div>
                  <span
                    className={`status-dot ${u.is_online ? "online" : "offline"}`}
                    title={u.is_online ? "Online" : "Offline"}
                  />
                </div>
                <div className="search-result-info">
                  <div className="search-result-name">{u.name}</div>
                  <div className="search-result-status">
                    {u.is_online ? "Online" : "Offline"}
                  </div>
                </div>
              </button>
            ))}
        </div>
      )}
    </div>
  );
}
