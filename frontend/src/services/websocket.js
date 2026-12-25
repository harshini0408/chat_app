import { WS_BASE_URL } from "./api";

export class ChatWebSocket {
  // getToken: async () => fresh Firebase ID token
  constructor(getToken) {
    this.getToken = getToken;
    this.ws = null;
    this.authenticated = false;
    this.connecting = false;
    this.shouldReconnect = true;
    this.retryCount = 0;
    this.reconnectTimer = null;
    this.messageListeners = new Set();
    this.statusListeners = new Set();
  }

  async connect() {
    if (this.connecting) return;
    if (
      this.ws &&
      (this.ws.readyState === WebSocket.OPEN ||
        this.ws.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }

    this.connecting = true;
    let token = null;
    try {
      token = await this.getToken();
    } catch {
      token = null;
    }
    this.connecting = false;
    if (!this.shouldReconnect) return;
    if (!token) {
      this._scheduleReconnect();
      return;
    }

    // The token is sent as the first frame, never in the URL.
    const socket = new WebSocket(`${WS_BASE_URL.replace(/\/$/, "")}/ws`);
    this.ws = socket;
    this.authenticated = false;

    socket.onopen = () => {
      socket.send(JSON.stringify({ type: "auth", token }));
    };

    socket.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        if (!this.authenticated) {
          if (data.type === "auth_ok") {
            this.authenticated = true;
            this.retryCount = 0;
            this._notifyStatus("connected");
          }
          return;
        }
        this.messageListeners.forEach((cb) => cb(data));
      } catch {
        // Ignore malformed frames
      }
    };

    socket.onclose = (event) => {
      if (this.ws === socket) this.ws = null;
      this.authenticated = false;
      this._notifyStatus("disconnected");

      // 4001 = auth rejected; reconnect gets a fresh token (may be expired one).
      if (event.code === 4001 && this.retryCount >= 3) {
        this.shouldReconnect = false;
        return;
      }
      this._scheduleReconnect();
    };

    socket.onerror = () => {
      // onclose handles reconnect
    };
  }

  _scheduleReconnect() {
    if (!this.shouldReconnect) return;
    const delay = Math.min(1000 * 2 ** this.retryCount, 15000);
    this.retryCount += 1;
    this.reconnectTimer = setTimeout(() => {
      this.connect();
    }, delay);
  }

  disconnect() {
    this.shouldReconnect = false;
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.authenticated = false;
    this._notifyStatus("disconnected");
  }

  send(payload) {
    if (
      this.ws &&
      this.authenticated &&
      this.ws.readyState === WebSocket.OPEN
    ) {
      this.ws.send(JSON.stringify(payload));
      return true;
    }
    return false;
  }

  onMessage(cb) {
    this.messageListeners.add(cb);
    return () => this.messageListeners.delete(cb);
  }

  onStatusChange(cb) {
    this.statusListeners.add(cb);
    return () => this.statusListeners.delete(cb);
  }

  _notifyStatus(status) {
    this.statusListeners.forEach((cb) => cb(status));
  }
}
