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

export interface StudentRegistrationData {
  email: string;
  password: string;
  first_name: string;
  last_name: string;
  career_id: number;
  semester: number;
  professional_summary?: string;
}

export interface CompanyRegistrationData {
  email: string;
  password: string;
  display_name: string;
  company: {
    commercial_name: string;
    legal_name?: string;
    tax_id?: string;
    sector?: string;
    city?: string;
    institutional_email?: string;
    phone?: string;
    contact_name?: string;
    description?: string;
  };
}

interface AuthContextValue {
  user: AuthUser | null;
  isInitializing: boolean;
  login: (email: string, password: string) => Promise<void>;
  registerStudent: (request: StudentRegistrationData) => Promise<void>;
  registerCompany: (request: CompanyRegistrationData) => Promise<void>;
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
      async registerStudent(request) {
        const { data } = await api.post<LoginResponse>("/auth/register/student", request);
        queryClient.clear();
        setAccessToken(data.access_token);
        setUser(data.user);
      },
      async registerCompany(request) {
        const { data } = await api.post<LoginResponse>("/auth/register/company", request);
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
    [isInitializing, queryClient, user],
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
