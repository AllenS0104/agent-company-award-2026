/**
 * 全局配置 Store — 管理 LLM Provider 配置状态
 */
import { create } from 'zustand';
import { getConfig, updateConfig as apiUpdateConfig, logout as apiLogout } from '../api/client';

interface ProviderStatus {
  configured: boolean;
  model: string;
}

interface ConfigState {
  // 状态
  isConfigured: boolean | null; // null = loading
  defaultProvider: string;
  providers: Record<string, ProviderStatus>;
  loading: boolean;
  error: string | null;

  // 动作
  fetchConfig: () => Promise<void>;
  updateConfig: (cfg: Record<string, string>) => Promise<void>;
  setConfigured: (value: boolean) => void;
  signOut: () => Promise<void>;
}

export const useConfigStore = create<ConfigState>((set) => ({
  isConfigured: null,
  defaultProvider: 'github',
  providers: {},
  loading: false,
  error: null,

  fetchConfig: async () => {
    set({ loading: true, error: null });
    try {
      const cfg = await getConfig();
      const anyConfigured = Object.values(cfg.providers || {}).some(
        (p: unknown) => (p as ProviderStatus).configured,
      );
      set({
        isConfigured: anyConfigured,
        defaultProvider: cfg.default_provider || 'github',
        providers: cfg.providers || {},
        loading: false,
      });
    } catch (err) {
      set({ isConfigured: false, loading: false, error: String(err) });
    }
  },

  updateConfig: async (cfg: Record<string, string>) => {
    set({ loading: true, error: null });
    try {
      await apiUpdateConfig(cfg);
      // 重新拉取最新配置
      const latest = await getConfig();
      const anyConfigured = Object.values(latest.providers || {}).some(
        (p: unknown) => (p as ProviderStatus).configured,
      );
      set({
        isConfigured: anyConfigured,
        defaultProvider: latest.default_provider || 'github',
        providers: latest.providers || {},
        loading: false,
      });
    } catch (err) {
      set({ loading: false, error: String(err) });
    }
  },

  setConfigured: (value: boolean) => set({ isConfigured: value }),

  signOut: async () => {
    try {
      await apiLogout();
    } catch {
      // ignore network errors during logout
    }
    set({
      isConfigured: false,
      defaultProvider: 'github',
      providers: {},
      loading: false,
      error: null,
    });
  },
}));
