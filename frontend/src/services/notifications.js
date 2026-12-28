import api from "./api";
import { Capacitor } from "@capacitor/core";
import { PushNotifications } from "@capacitor/push-notifications";
const DEVICE_ID_KEY = "chat_app_device_id";
const DEVICE_REGISTERED_KEY = "chat_app_device_registered";

const notificationListeners = new Set();
let pendingConversationId = null;

function generateInstallationId() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `inst-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

/**
 * Returns the persistent app-installation ID (never a hardware identifier).
 */
export function getOrCreateDeviceId() {
  try {
    let existing = localStorage.getItem(DEVICE_ID_KEY);
    if (!existing) {
      existing = generateInstallationId();
      localStorage.setItem(DEVICE_ID_KEY, existing);
    }
    return existing;
  } catch {
    return generateInstallationId();
  }
}

export function getStoredDeviceId() {
  try {
    return localStorage.getItem(DEVICE_ID_KEY);
  } catch {
    return null;
  }
}

function isDeviceMarkedRegistered() {
  try {
    return localStorage.getItem(DEVICE_REGISTERED_KEY) === "1";
  } catch {
    return false;
  }
}

function setDeviceMarkedRegistered(registered) {
  try {
    if (registered) {
      localStorage.setItem(DEVICE_REGISTERED_KEY, "1");
    } else {
      localStorage.removeItem(DEVICE_REGISTERED_KEY);
    }
  } catch {
    // Ignore storage quota/privacy errors
  }
}

/**
 * Registers or refreshes the device's FCM token with FastAPI.
 * The Axios interceptor automatically attaches the Firebase ID Bearer token.
 *
 * NOTE: Never pass a fabricated browser token here; Android FCM tokens will be
 * supplied by the native Capacitor Push Notifications plugin in the next phase.
 */
export async function registerDeviceToken({
  fcmToken,
  platform = "android",
  deviceId,
}) {
  if (typeof fcmToken !== "string" || !fcmToken.trim()) {
    throw new Error("A valid non-empty fcmToken is required.");
  }
  const targetDeviceId = (deviceId || getOrCreateDeviceId()).trim();
  const { data } = await api.post("/api/devices/register", {
    device_id: targetDeviceId,
    fcm_token: fcmToken.trim(),
    platform,
  });
  setDeviceMarkedRegistered(true);
  return data;
}

/**
 * Deactivates the current app installation's device registration on logout.
 * Skips the network call if no device was ever registered on this browser.
 */
export async function deactivateCurrentDevice(deviceId) {
  const targetDeviceId = deviceId || getStoredDeviceId();
  if (!targetDeviceId || (!deviceId && !isDeviceMarkedRegistered())) {
    return { deactivated: false, skipped: true };
  }
  const { data } = await api.delete("/api/devices/current", {
    data: { device_id: targetDeviceId },
    params: { device_id: targetDeviceId },
  });
  setDeviceMarkedRegistered(false);
  return data;
}

/**
 * Extracts `conversation_id` from a Capacitor notification action payload,
 * a raw FCM message payload, or a direct `{ conversation_id }` object.
 */
export function extractConversationIdFromNotification(payload) {
  if (!payload || typeof payload !== "object") return null;
  const candidate =
    payload?.notification?.data?.conversation_id ??
    payload?.data?.conversation_id ??
    payload?.conversation_id;
  return typeof candidate === "string" && candidate.trim()
    ? candidate.trim()
    : null;
}

/**
 * Dispatches a notification tap to active listeners (e.g. Dashboard),
 * or buffers the conversation_id until the chat screen mounts.
 */
export function handleNotificationClick(payload) {
  const conversationId = extractConversationIdFromNotification(payload);
  if (!conversationId) return null;

  if (notificationListeners.size === 0) {
    pendingConversationId = conversationId;
    return conversationId;
  }

  notificationListeners.forEach((listener) => {
    try {
      listener(conversationId);
    } catch {
      // Keep remaining listeners running
    }
  });
  return conversationId;
}

export function onNotificationOpen(listener) {
  notificationListeners.add(listener);
  return () => {
    notificationListeners.delete(listener);
  };
}

export function consumePendingConversationId() {
  const id = pendingConversationId;
  pendingConversationId = null;
  return id;
}

/**
 * Placeholder hook for the upcoming native Android (Capacitor) phase.
 * Intentionally does NOT request browser Web Push or generate fake tokens.
 *
 * Next phase will wire:
 *   1. PushNotifications.requestPermissions()
 *   2. PushNotifications.register()
 *   3. 'registration' listener -> registerDeviceToken({ fcmToken: token.value, platform: 'android' })
 *   4. 'pushNotificationActionPerformed' listener -> handleNotificationClick(action)
 */
let pushListenersReady = false;
let pushInitPromise = null;

export async function initNativePushNotifications() {
  // Push notifications are only configured for the Android app.
  if (!Capacitor.isNativePlatform()) {
    return;
  }

  // Prevent simultaneous initialization calls.
  if (pushInitPromise) {
    return pushInitPromise;
  }

  pushInitPromise = (async () => {
    try {
      // Attach listeners only once for the app session.
      if (!pushListenersReady) {
        await PushNotifications.addListener(
          "registration",
          async (token) => {
            try {
              await registerDeviceToken({
                fcmToken: token.value,
                platform: "android",
              });

              console.log("FCM device registered successfully.");
            } catch (error) {
              console.error(
                "Backend device registration failed:",
                error
              );
            }
          }
        );

        await PushNotifications.addListener(
          "registrationError",
          (error) => {
            console.error("FCM registration error:", error);
          }
        );

        await PushNotifications.addListener(
          "pushNotificationActionPerformed",
          (action) => {
            handleNotificationClick(action.notification);
          }
        );

        pushListenersReady = true;
      }

      // Check notification permission.
      let permission = await PushNotifications.checkPermissions();

      if (permission.receive === "prompt") {
        permission = await PushNotifications.requestPermissions();
      }

      if (permission.receive !== "granted") {
        console.warn("Notification permission was not granted.");
        return;
      }

      // This triggers the registration event containing the FCM token.
      await PushNotifications.register();

    } catch (error) {
      console.error("Push notification initialization failed:", error);
      throw error;
    } finally {
      pushInitPromise = null;
    }
  })();

  return pushInitPromise;
}
