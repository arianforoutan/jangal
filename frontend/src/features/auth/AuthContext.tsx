import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { apiRequest, getStoredToken, setStoredToken } from '../../services/apiClient';
import type { TokenResponse, User } from '../../types/api';

interface AuthContextValue {
  user: User | null;
  isLoading: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  canManageData: boolean;
  canReviewAnomalies: boolean;
  isAdmin: boolean;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);

  const loadCurrentUser = useCallback(async () => {
    const token = getStoredToken();
    if (!token) {
      setUser(null);
      setIsLoading(false);
      return;
    }
    try {
      const me = await apiRequest<User>('/users/me');
      setUser(me);
    } catch {
      setStoredToken(null);
      setUser(null);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCurrentUser();
    const handleUnauth = () => {
      setUser(null);
    };
    window.addEventListener('zagros:unauthorized', handleUnauth);
    return () => window.removeEventListener('zagros:unauthorized', handleUnauth);
  }, [loadCurrentUser]);

  const login = async (username: string, password: string) => {
    const res = await apiRequest<TokenResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    });
    setStoredToken(res.access_token);
    setUser(res.user);
  };

  const logout = async () => {
    try {
      await apiRequest('/auth/logout', { method: 'POST' });
    } catch {
      // Ignore logout network error
    } finally {
      setStoredToken(null);
      setUser(null);
    }
  };

  const role = user?.role;
  const isAdmin = role === 'admin';
  const canManageData = role === 'admin' || role === 'data_manager' || role === 'expert';
  const canReviewAnomalies = role === 'admin' || role === 'expert';

  return (
    <AuthContext.Provider
      value={{
        user,
        isLoading,
        login,
        logout,
        canManageData,
        canReviewAnomalies,
        isAdmin,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return ctx;
}
