import {
  createContext,
  useContext,
  useEffect,
  useState,
} from "react";

import { supabase } from "../lib/supabase";
import api, {
  clearStoredLocalSession,
  getStoredLocalSession,
  saveStoredLocalSession,
} from "../services/api";

// Create authentication context
const AuthContext = createContext(null);

function clearLegacyPrivateStorage() {
  const keys = [
    "finresearch_reports_v6",
    "finresearch_kb_records_v3",
    "finresearch_orchestration_state_v4"
  ];

  try {
    for (const key of keys) {
      localStorage.removeItem(key);
    }

    for (let i = localStorage.length - 1; i >= 0; i--) {
      const key = localStorage.key(i);

      if (key?.startsWith("finresearch_chat_history_v5_")) {
        localStorage.removeItem(key);
      }
    }
  } catch (error) {
    console.warn("Legacy cache cleanup failed");
  }
}

function clearStaleSupabaseTokens() {
  try {
    for (let i = localStorage.length - 1; i >= 0; i--) {
      const key = localStorage.key(i);
      if (key && /^sb-.*-auth-token/.test(key)) {
        localStorage.removeItem(key);
      }
    }
  } catch {}
}

// Provider component
export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [session, setSession] = useState(null);
  const [loading, setLoading] = useState(true);
  const [authStatus, setAuthStatus] = useState(null);

  useEffect(() => {
    let active = true;
    let subscription = null;
    clearLegacyPrivateStorage();

    async function initAuth() {
      let status = null;
      try {
        status = await api.getAuthStatus();
      } catch {
        status = {
          local_auth_enabled: true,
          supabase_configured: Boolean(import.meta.env.VITE_SUPABASE_URL),
          supabase_available: false,
          recommended_mode: "local",
        };
      }
      if (!active) return;
      setAuthStatus(status);

      // 1. Restore valid local session if present
      const localSession = getStoredLocalSession();
      if (localSession?.access_token) {
        try {
          const me = await api.getAuthMe();
          if (!active) return;
          const verifiedUser = {
            ...localSession.user,
            id: me.id || localSession.user.id,
            email: me.email || localSession.user.email,
            user_metadata: {
              ...(localSession.user.user_metadata || {}),
              full_name: me.name || localSession.user.user_metadata?.full_name,
            },
          };
          setSession({ ...localSession, user: verifiedUser });
          setUser(verifiedUser);
          setLoading(false);
          return;
        } catch (err) {
          if (err?.status === 401) {
            clearStoredLocalSession();
          } else {
            // Backend temporarily restarting; keep valid non-expired local session
            if (!active) return;
            setSession(localSession);
            setUser(localSession.user);
            setLoading(false);
            return;
          }
        }
      }

      // 2. Only initialize Supabase session if Supabase Auth is reachable
      if (status?.supabase_available) {
        const listener = supabase.auth.onAuthStateChange((_event, nextSession) => {
          if (!active) return;
          if (!getStoredLocalSession()) {
            setSession(nextSession);
            setUser(nextSession?.user ?? null);
            setLoading(false);
          }
        });
        subscription = listener?.data?.subscription || null;

        try {
          const { data, error } = await supabase.auth.getSession();
          if (error) {
            console.error("Session error:", error.message);
          }
          if (active && !getStoredLocalSession()) {
            setSession(data?.session ?? null);
            setUser(data?.session?.user ?? null);
          }
        } catch (err) {
          console.warn("Supabase session lookup failed:", err);
        }
      } else {
        // Prevent @supabase/supabase-js from looping on a paused/unreachable project token
        clearStaleSupabaseTokens();
        if (active) {
          setSession(null);
          setUser(null);
        }
      }

      if (active) {
        setLoading(false);
      }
    }

    initAuth();

    return () => {
      active = false;
      subscription?.unsubscribe?.();
    };
  }, []);

  const signInWithPassword = async (email, password) => {
    try {
      const data = await api.loginLocal(email, password);
      const localSession = {
        access_token: data.access_token,
        expires_at: data.expires_at,
        user: data.user,
      };
      saveStoredLocalSession(localSession);
      setSession(localSession);
      setUser(data.user);
      return { error: null };
    } catch (err) {
      return { error: err };
    }
  };

  const registerWithPassword = async (email, password, fullName = "") => {
    try {
      const data = await api.registerLocal(email, password, fullName);
      const localSession = {
        access_token: data.access_token,
        expires_at: data.expires_at,
        user: data.user,
      };
      saveStoredLocalSession(localSession);
      setSession(localSession);
      setUser(data.user);
      return { error: null };
    } catch (err) {
      return { error: err };
    }
  };

  // Google sign-in (Supabase)
  const signInWithGoogle = async () => {
    if (authStatus && !authStatus.supabase_available) {
      return {
        error: new Error(
          "Supabase project is paused or unreachable. Please sign in with a local account above."
        ),
      };
    }
    const { error } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: {
        redirectTo: window.location.origin,
      },
    });

    return { error };
  };

  // Sign out
  const signOut = async () => {
    clearStoredLocalSession();
    clearStaleSupabaseTokens();
    clearLegacyPrivateStorage();
    setSession(null);
    setUser(null);

    try {
      const { error } = await supabase.auth.signOut({ scope: "local" });
      return { error: error || null };
    } catch {
      return { error: null };
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        session,
        loading,
        authStatus,
        signInWithPassword,
        registerWithPassword,
        signInWithGoogle,
        signOut,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

// Custom hook to access authentication
export function useAuth() {
  const context = useContext(AuthContext);

  if (!context) {
    throw new Error(
      "useAuth must be used inside AuthProvider"
    );
  }

  return context;
}
