/** Client auth state. Tokens live in localStorage (read by the axios interceptor in lib/api.ts). */
import { create } from "zustand";
import { changePassword as apiChangePassword, errorMessage, fetchMe, login as apiLogin, logoutApi, mfaVerify, register as apiRegister, tokens, type User } from "@/lib/api";

export type LoginResult = { kind: "ok"; user: User } | { kind: "mfa"; mfaToken: string };

interface AuthState {
  user: User | null;
  isLoading: boolean;
  error: string | null;
  login: (email: string, password: string) => Promise<LoginResult>;
  completeMfa: (mfaToken: string, code: string) => Promise<User>;
  register: (email: string, password: string, fullName: string, lab?: string | null) => Promise<User>;
  changePassword: (current: string, next: string) => Promise<void>;
  logout: () => Promise<void>;
  hydrate: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null, isLoading: false, error: null,

  login: async (email, password) => {
    set({ isLoading: true, error: null });
    try {
      const t = await apiLogin(email, password);
      if (t.mfa_required && t.mfa_token) { set({ isLoading: false }); return { kind: "mfa", mfaToken: t.mfa_token } as LoginResult; }
      tokens.set(t.access_token as string, t.refresh_token as string);
      const user = await fetchMe();
      set({ user, isLoading: false });
      return { kind: "ok", user } as LoginResult;
    } catch (err) {
      const message = errorMessage(err, "Login failed. Please try again.");
      set({ isLoading: false, error: message });
      throw new Error(message);
    }
  },

  completeMfa: async (mfaToken, code) => {
    set({ isLoading: true, error: null });
    try {
      const t = await mfaVerify(mfaToken, code);
      tokens.set(t.access_token, t.refresh_token);
      const user = await fetchMe();
      set({ user, isLoading: false });
      return user;
    } catch (err) {
      const message = errorMessage(err, "That code did not work. Please try again.");
      set({ isLoading: false, error: message });
      throw new Error(message);
    }
  },

  register: async (email, password, fullName, lab) => {
    set({ isLoading: true, error: null });
    try {
      const user = await apiRegister(email, password, fullName, lab);
      set({ isLoading: false });
      return user;
    } catch (err) {
      const message = errorMessage(err, "Registration failed. Please try again.");
      set({ isLoading: false, error: message });
      throw new Error(message);
    }
  },

  changePassword: async (current, next) => {
    set({ isLoading: true, error: null });
    try {
      await apiChangePassword(current, next);
      tokens.clear();           // every session is revoked server-side; sign in again with the new password
      set({ isLoading: false, user: null });
    } catch (err) {
      const message = errorMessage(err);
      set({ isLoading: false, error: message });
      throw new Error(message);
    }
  },

  logout: async () => {
    await logoutApi();
    tokens.clear();
    set({ user: null });
  },

  hydrate: async () => {
    if (!tokens.access && !tokens.refresh) return;
    try {
      set({ user: await fetchMe() });
    } catch {
      tokens.clear();
    }
  },

  refreshUser: async () => { try { set({ user: await fetchMe() }); } catch { /* keep the old value */ } },
}));
