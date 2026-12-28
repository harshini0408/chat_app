
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";

import {
  createUserWithEmailAndPassword,
  onAuthStateChanged,
  signInWithEmailAndPassword,
  signInWithPopup,
  signInWithCredential,
  GoogleAuthProvider,
  signOut,
  updateProfile,
} from "firebase/auth";

import { Capacitor } from "@capacitor/core";
import { FirebaseAuthentication } from "@capacitor-firebase/authentication";

import { auth, googleProvider } from "../firebase/firebase";
import { setUnauthorizedHandler } from "../services/api";
import { createSessionApi } from "../services/auth";

import {
  deactivateCurrentDevice,
  initNativePushNotifications,
} from "../services/notifications";

const AuthContext = createContext(null);

const FIREBASE_ERRORS = {
  "auth/email-already-in-use": "An account with this email already exists.",
  "auth/invalid-email": "Please enter a valid email address.",
  "auth/weak-password": "Password must be at least 6 characters.",
  "auth/user-not-found": "Invalid email or password.",
  "auth/wrong-password": "Invalid email or password.",
  "auth/invalid-credential": "Invalid email or password.",
  "auth/too-many-requests": "Too many attempts. Please try again later.",
  "auth/network-request-failed": "Network error. Check your connection.",
  "auth/popup-closed-by-user": "Google sign-in was cancelled.",
  "auth/cancelled-popup-request": "Google sign-in was cancelled.",
  "auth/popup-blocked": "Popup blocked. Allow popups and try again.",
  "auth/account-exists-with-different-credential":
    "This email is registered with a different sign-in method.",
  "auth/user-disabled": "This account has been disabled.",
};

export function getAuthErrorMessage(
  error,
  fallback = "Authentication failed."
) {
  const code = error?.code;

  if (code && FIREBASE_ERRORS[code]) {
    return FIREBASE_ERRORS[code];
  }

  const detail = error?.response?.data?.detail;

  if (typeof detail === "string") {
    return detail;
  }

  return error?.message || fallback;
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  // Prevent auth-state listener races during explicit login/signup flows.
  const busyRef = useRef(false);

  // Initialize Android push notifications without affecting authentication.
  const initializePushNotifications = useCallback(() => {
    initNativePushNotifications().catch((error) => {
      console.warn(
        "Could not initialize push notifications:",
        error
      );
    });
  }, []);

  const logout = useCallback(
    async ({ skipRemoteDeactivate = false } = {}) => {
      if (!skipRemoteDeactivate && auth.currentUser) {
        await deactivateCurrentDevice().catch(() => { });
      }

      setUser(null);

      try {
        await signOut(auth);
      } catch {
        // Ignore sign-out errors.
      }
    },
    []
  );

  useEffect(() => {
    setUnauthorizedHandler(() =>
      logout({ skipRemoteDeactivate: true })
    );
  }, [logout]);

  // Restore session after refresh and react to Firebase auth changes.
  useEffect(() => {
    return onAuthStateChanged(auth, async (fbUser) => {
      if (busyRef.current) return;

      if (!fbUser) {
        setUser(null);
        setLoading(false);
        return;
      }

      try {
        const profile = await createSessionApi();

        setUser(profile);

        // Register this Android installation for FCM.
        initializePushNotifications();
      } catch {
        await signOut(auth).catch(() => { });
        setUser(null);
      } finally {
        setLoading(false);
      }
    });
  }, [initializePushNotifications]);

  const runFlow = useCallback(
    async (fn) => {
      busyRef.current = true;

      try {
        const profile = await fn();

        setUser(profile);

        // Register after successful login/signup.
        initializePushNotifications();

        return profile;
      } catch (err) {
        await signOut(auth).catch(() => { });
        setUser(null);
        throw err;
      } finally {
        busyRef.current = false;
      }
    },
    [initializePushNotifications]
  );

  // Email/password login.
  const login = useCallback(
    (email, password) =>
      runFlow(async () => {
        await signInWithEmailAndPassword(auth, email, password);
        return createSessionApi();
      }),
    [runFlow]
  );

  // Email/password signup.
  const signup = useCallback(
    ({ name, email, password }) =>
      runFlow(async () => {
        const cred = await createUserWithEmailAndPassword(
          auth,
          email,
          password
        );

        await updateProfile(cred.user, {
          displayName: name,
        });

        await cred.user.getIdToken(true);

        return createSessionApi(name);
      }),
    [runFlow]
  );

  // Google login: native authentication on Android, popup on web.
  const loginWithGoogle = useCallback(
    () =>
      runFlow(async () => {
        if (Capacitor.isNativePlatform()) {
          // Step 1: Open native Google sign-in.
          const result =
            await FirebaseAuthentication.signInWithGoogle();

          // Step 2: Obtain the Google ID token.
          const idToken = result.credential?.idToken;

          if (!idToken) {
            throw new Error(
              "Google sign-in did not return an ID token."
            );
          }

          // Step 3: Authenticate Firebase JavaScript SDK.
          const credential =
            GoogleAuthProvider.credential(idToken);

          await signInWithCredential(auth, credential);
        } else {
          // Browser-based Google sign-in.
          await signInWithPopup(auth, googleProvider);
        }

        // Step 4: Create/retrieve the backend MongoDB session.
        return createSessionApi();
      }),
    [runFlow]
  );

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        login,
        signup,
        loginWithGoogle,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);

  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }

  return ctx;
}
