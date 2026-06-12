/**
 * 讨论会话 Store — 管理 SSE 讨论流的全局状态
 *
 * 解决"切换页面后丢失讨论上下文"的问题：
 * 状态持久在 Zustand 中，不随组件卸载而丢失
 */
import { create } from 'zustand';
import type { MessageData, DecisionData, TaskData } from '../types';

interface DiscussState {
  // 流式讨论状态
  messages: MessageData[];
  decision: DecisionData | null;
  tasks: TaskData[];
  threadId: string;
  topic: string;
  mode: string;
  isStreaming: boolean;
  error: string | null;
  completed: boolean;

  // 最近的讨论列表（侧边栏快速访问）
  recentThreads: Array<{ id: string; topic: string; mode: string; status: string }>;

  // 动作
  addMessage: (msg: MessageData) => void;
  setDecision: (decision: DecisionData) => void;
  setTasks: (tasks: TaskData[]) => void;
  setThreadId: (id: string) => void;
  setTopic: (topic: string) => void;
  setMode: (mode: string) => void;
  setStreaming: (value: boolean) => void;
  setError: (error: string | null) => void;
  setCompleted: (value: boolean) => void;
  setRecentThreads: (threads: Array<{ id: string; topic: string; mode: string; status: string }>) => void;
  reset: () => void;
}

const initialState = {
  messages: [] as MessageData[],
  decision: null as DecisionData | null,
  tasks: [] as TaskData[],
  threadId: '',
  topic: '',
  mode: 'debate',
  isStreaming: false,
  error: null as string | null,
  completed: false,
  recentThreads: [] as Array<{ id: string; topic: string; mode: string; status: string }>,
};

export const useDiscussStore = create<DiscussState>((set) => ({
  ...initialState,

  addMessage: (msg) => set((s) => ({ messages: [...s.messages, msg] })),
  setDecision: (decision) => set({ decision }),
  setTasks: (tasks) => set({ tasks }),
  setThreadId: (id) => set({ threadId: id }),
  setTopic: (topic) => set({ topic }),
  setMode: (mode) => set({ mode }),
  setStreaming: (value) => set({ isStreaming: value }),
  setError: (error) => set({ error }),
  setCompleted: (value) => set({ completed: value }),
  setRecentThreads: (threads) => set({ recentThreads: threads }),
  reset: () => set({ ...initialState, recentThreads: useDiscussStore.getState().recentThreads }),
}));
