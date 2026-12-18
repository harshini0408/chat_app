import { WS_BASE_URL } from "./api";

export class ChatWebSocket {
  constructor(token) {
    this.token = token;
    this.ws = null;
    this.shouldReconnect = true;
    this.retryCount = 0;
    this.reconnectTimer = null;
    this.messageListeners = new Set();
    this.statusListeners = new Set();
  }

  connect() {
    if (!this.token) return;
    if (
      this.ws &&
      (this.ws.readyState === WebSocket.OPEN ||
        this.ws.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }

    const url = `${WS_BASE_URL.replace(/\/$/, "")}/ws/${encodeURIComponent(
      this.token
    )}`;
    const socket = new WebSocket(url);
    this.ws = socket;

    socket.onopen = () => {
      this.retryCount = 0;
      this._notifyStatus("connected");
    };

    socket.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        this.messageListeners.forEach((cb) => cb(data));
      } catch {
        // Ignore malformed frames
      }
    };

    socket.onclose = (event) => {
      this.ws = null;
      this._notifyStatus("disconnected");

      if (event.code === 4001) {
        this.shouldReconnect = false;
        return;
      }

      if (this.shouldReconnect) {
        const delay = Math.min(1000 * 2 ** this.retryCount, 15000);
        this.retryCount += 1;
        this.reconnectTimer = setTimeout(() => {
          this.connect();
        }, delay);
      }
    };

    socket.onerror = () => {
      // onclose handles reconnect
    };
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
    this._notifyStatus("disconnected");
  }

  send(payload) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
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
