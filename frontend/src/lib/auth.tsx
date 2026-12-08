"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { apiFetch, UserPublic } from "./api";

interface AuthContextValue {
  user: UserPublic | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue>({
  user: null,
  loading: true,
  login: async () => {},
  logout: () => {},
});

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserPublic | null>(null);
  const [loading, setLoading] = useState(true);
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    const token = typeof window !== "undefined" ? localStorage.getItem("complilens_token") : null;
    if (!token) {
      setLoading(false);
      if (pathname !== "/login") router.replace("/login");
      return;
    }
    apiFetch<UserPublic>("/api/auth/me")
      .then((u) => setUser(u))
      .catch(() => {
        localStorage.removeItem("complilens_token");
        setUser(null);
        if (pathname !== "/login") router.replace("/login");
      })
      .finally(() => setLoading(false));
  }, [pathname, router]);

  const login = async (email: string, password: string) => {
    const res = await apiFetch<{ access_token: string; user: UserPublic }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    localStorage.setItem("complilens_token", res.access_token);
    setUser(res.user);
    router.push("/");
  };

  const logout = () => {
    localStorage.removeItem("complilens_token");
    setUser(null);
    router.push("/login");
  };

  return <AuthContext.Provider value={{ user, loading, login, logout }}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  return useContext(AuthContext);
}
