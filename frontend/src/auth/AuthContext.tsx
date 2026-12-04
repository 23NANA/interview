import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { authApi, type CurrentUser, type LoginRequest, type RegisterRequest } from '../api/auth';

interface AuthContextValue {
  user: CurrentUser | null;
  loading: boolean;
  login: (request: LoginRequest) => Promise<void>;
  register: (request: RegisterRequest) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshUser = useCallback(async () => {
    try {
      // CookieCsrfTokenRepository only sends XSRF-TOKEN after this endpoint
      // has been requested. Initialize it before any protected write request.
      await authApi.csrf();
      setUser(await authApi.me());
    } catch {
      setUser(null);
    }
  }, []);

  useEffect(() => {
    refreshUser().finally(() => setLoading(false));
  }, [refreshUser]);

  const value = useMemo<AuthContextValue>(() => ({
    user,
    loading,
    login: async (request) => {
      setUser(await authApi.login(request));
      // Refresh the token after authentication/session establishment so the
      // client also works when the server rotates the session or CSRF token.
      await authApi.csrf();
    },
    register: async (request) => {
      await authApi.register(request);
      setUser(await authApi.login({ account: request.username, password: request.password }));
      await authApi.csrf();
    },
    logout: async () => {
      await authApi.logout();
      setUser(null);
    },
    refreshUser,
  }), [loading, refreshUser, user]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within AuthProvider');
  }
  return context;
}
