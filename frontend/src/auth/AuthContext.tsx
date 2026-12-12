import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, getStoredAccessToken, setAccessToken, setUnauthorizedHandler } from "../services/api";

export type UserRole = "admin" | "coordinator" | "company" | "student";

export interface AuthUser {
  id: number;
  username: string;
  email: string;
  display_name: string;
  is_active: boolean;
  roles: UserRole[];
}

interface LoginResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: AuthUser;
}

interface ChangePasswordRequest {
  current_password: string;
  new_password: string;
}

interface AuthContextValue {
  user: AuthUser | null;
  isInitializing: boolean;
  login: (email: string, password: string) => Promise<void>;
  changePassword: (request: ChangePasswordRequest) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isInitializing, setIsInitializing] = useState(true);
  const queryClient = useQueryClient();

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setAccessToken(null);
      setUser(null);
      queryClient.clear();
    });
    const token = getStoredAccessToken();
    if (token) {
      setAccessToken(token);
      api.get<AuthUser>("/auth/me", { timeout: 5000 })
        .then(({ data }) => setUser(data))
        .catch(() => {
          setAccessToken(null);
          setUser(null);
          queryClient.clear();
        })
        .finally(() => setIsInitializing(false));
    } else {
      setIsInitializing(false);
    }
    return () => setUnauthorizedHandler(null);
  }, [queryClient]);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isInitializing,
      async login(email, password) {
        const { data } = await api.post<LoginResponse>("/auth/login", { identifier: email, password });
        queryClient.clear();
        setAccessToken(data.access_token);
        setUser(data.user);
      },
      async changePassword(request) {
        const { data } = await api.post<LoginResponse>("/auth/change-password", request);
        queryClient.clear();
        setAccessToken(data.access_token);
        setUser(data.user);
      },
      logout() {
        setAccessToken(null);
        setUser(null);
        queryClient.clear();
      },
    }),
    [queryClient, user],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (context === null) {
    throw new Error("useAuth debe utilizarse dentro de AuthProvider.");
  }
  return context;
}
