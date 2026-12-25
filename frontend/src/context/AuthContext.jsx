import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import {
  createUserWithEmailAndPassword,
  onAuthStateChanged,
  signInWithEmailAndPassword,
  signInWithPopup,
  signOut,
  updateProfile,
} from "firebase/auth";
import { auth, googleProvider } from "../firebase/firebase";
import { setUnauthorizedHandler } from "../services/api";
import { createSessionApi } from "../services/auth";
import { deactivateCurrentDevice } from "../services/notifications";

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

export function getAuthErrorMessage(error, fallback = "Authentication failed.") {
  const code = error?.code;
  if (code && FIREBASE_ERRORS[code]) return FIREBASE_ERRORS[code];
  const detail = error?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  return error?.message || fallback;
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null); // MongoDB profile
  const [loading, setLoading] = useState(true);
  // While an explicit login/signup flow runs, it syncs the profile itself;
  // the auth-state listener must not race it.
  const busyRef = useRef(false);

  const logout = useCallback(async ({ skipRemoteDeactivate = false } = {}) => {
    if (!skipRemoteDeactivate && auth.currentUser) {
      await deactivateCurrentDevice().catch(() => {});
    }
    setUser(null);
    try {
      await signOut(auth);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => logout({ skipRemoteDeactivate: true }));
  }, [logout]);

  // Restores the session after refresh and reacts to sign-in/out.
  useEffect(() => {
    return onAuthStateChanged(auth, async (fbUser) => {
      if (busyRef.current) return;
      if (!fbUser) {
        setUser(null);
        setLoading(false);
        return;
      }
      try {
        setUser(await createSessionApi());
      } catch {
        await signOut(auth).catch(() => {});
        setUser(null);
      } finally {
        setLoading(false);
      }
    });
  }, []);

  const runFlow = useCallback(async (fn) => {
    busyRef.current = true;
    try {
      const profile = await fn();
      setUser(profile);
      return profile;
    } catch (err) {
      await signOut(auth).catch(() => {});
      setUser(null);
      throw err;
    } finally {
      busyRef.current = false;
    }
  }, []);

  const login = useCallback(
    (email, password) =>
      runFlow(async () => {
        await signInWithEmailAndPassword(auth, email, password);
        return createSessionApi();
      }),
    [runFlow]
  );

  const signup = useCallback(
    ({ name, email, password }) =>
      runFlow(async () => {
        const cred = await createUserWithEmailAndPassword(auth, email, password);
        await updateProfile(cred.user, { displayName: name });
        await cred.user.getIdToken(true); // refresh so the token carries `name`
        return createSessionApi(name);
      }),
    [runFlow]
  );

  const loginWithGoogle = useCallback(
    () =>
      runFlow(async () => {
        await signInWithPopup(auth, googleProvider);
        return createSessionApi();
      }),
    [runFlow]
  );

  return (
    <AuthContext.Provider
      value={{ user, loading, login, signup, loginWithGoogle, logout }}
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
