import axios from "axios";
import { auth } from "../firebase/firebase";

export const API_BASE_URL =
  import.meta.env.VITE_API_URL || "http://localhost:8000";

export const WS_BASE_URL =
  import.meta.env.VITE_WS_URL || "ws://localhost:8000";

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    "Content-Type": "application/json",
  },
});

let onUnauthorized = null;

export function setUnauthorizedHandler(handler) {
  onUnauthorized = handler;
}

// Returns a fresh Firebase ID token (the SDK refreshes it when near expiry).
export async function getIdToken(forceRefresh = false) {
  const current = auth.currentUser;
  return current ? current.getIdToken(forceRefresh) : null;
}

api.interceptors.request.use(async (config) => {
  const token = await getIdToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const status = error?.response?.status;
    const config = error?.config;
    if (status === 401 && config) {
      // Token may have just expired: refresh once and retry.
      if (!config._retried && auth.currentUser) {
        config._retried = true;
        try {
          const token = await getIdToken(true);
          config.headers.Authorization = `Bearer ${token}`;
          return await api.request(config);
        } catch (retryError) {
          error = retryError;
        }
      }
      const isDeviceDeactivate =
        typeof config.url === "string" &&
        config.url.includes("/api/devices/current");
      if (
        error?.response?.status === 401 &&
        onUnauthorized &&
        !isDeviceDeactivate
      ) {
        onUnauthorized();
      }
    }
    return Promise.reject(error);
  }
);

export function getErrorMessage(error, fallback = "Something went wrong") {
  const detail = error?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail[0]?.msg || fallback;
  }
  return error?.message || fallback;
}

export default api;
