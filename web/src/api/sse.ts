/**
 * SSE 客户端 — 加固版
 *
 * 改进点:
 * - 支持多行 data: 字段
 * - 自动重连 (指数退避)
 * - 错误边界
 * - 连接超时
 */
import type { MessageData, DecisionData, TaskData } from '../types';

export interface SSECallbacks {
  onMessage: (msg: MessageData) => void;
  onDecision: (decision: DecisionData) => void;
  onTasks: (tasks: TaskData[]) => void;
  onDone: (data: { thread_id: string; success: boolean; error: string }) => void;
  onError: (error: string) => void;
  onReconnecting?: (attempt: number) => void;
}

export interface SSEOptions {
  maxRetries?: number;
  baseDelay?: number;     // ms
  connectTimeout?: number; // ms
}

const DEFAULT_OPTIONS: Required<SSEOptions> = {
  maxRetries: 3,
  baseDelay: 1000,
  connectTimeout: 30000,
};

/**
 * 解析 SSE 文本流为事件列表
 * 支持多行 data: 字段（按 SSE 规范，多个 data: 行用 \n 连接）
 */
function parseSSEEvents(text: string): Array<{ event: string; data: string }> {
  const events: Array<{ event: string; data: string }> = [];
  const blocks = text.split('\n\n');

  for (const block of blocks) {
    if (!block.trim()) continue;

    let event = '';
    const dataLines: string[] = [];

    for (const line of block.split('\n')) {
      if (line.startsWith('event: ')) {
        event = line.slice(7).trim();
      } else if (line.startsWith('data: ')) {
        dataLines.push(line.slice(6));
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5));
      }
      // ignore id:, retry:, comments (:) for now
    }

    if (event && dataLines.length > 0) {
      events.push({ event, data: dataLines.join('\n') });
    }
  }

  return events;
}

function dispatchEvent(
  eventType: string,
  data: string,
  callbacks: SSECallbacks,
): void {
  try {
    const parsed = JSON.parse(data);
    switch (eventType) {
      case 'message':
        callbacks.onMessage(parsed);
        break;
      case 'decision':
        callbacks.onDecision(parsed);
        break;
      case 'tasks':
        callbacks.onTasks(parsed.tasks || parsed);
        break;
      case 'done':
        callbacks.onDone(parsed);
        break;
      case 'error':
        callbacks.onError(parsed.error || 'Unknown server error');
        break;
    }
  } catch {
    // JSON parse 失败 — 跳过该事件
    console.warn(`[SSE] Failed to parse event "${eventType}":`, data.slice(0, 200));
  }
}

/**
 * 发起 SSE 流式讨论请求（带重连和加固解析）
 */
export function streamDiscussSSE(
  body: {
    topic: string;
    mode?: string;
    max_rounds?: number;
    extended_agents?: boolean;
    provider?: string;
    model?: string;
  },
  callbacks: SSECallbacks,
  options?: SSEOptions,
): AbortController {
  const opts = { ...DEFAULT_OPTIONS, ...options };
  const controller = new AbortController();
  let retryCount = 0;

  async function connect() {
    try {
      const timeoutId = setTimeout(() => {
        if (!controller.signal.aborted) {
          controller.abort();
          callbacks.onError('Connection timeout');
        }
      }, opts.connectTimeout);

      const response = await fetch('/api/discuss/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        signal: controller.signal,
      });

      clearTimeout(timeoutId);

      if (!response.ok) {
        const text = await response.text().catch(() => '');
        callbacks.onError(`API error ${response.status}: ${text || response.statusText}`);
        return;
      }

      const reader = response.body?.getReader();
      if (!reader) {
        callbacks.onError('No response body');
        return;
      }

      // 成功连接，重置重试计数
      retryCount = 0;

      const decoder = new TextDecoder();
      let buffer = '';
      let isDone = false;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });

        // 按双换行分割完整事件块，保留最后一个不完整的块
        const lastDoubleNewline = buffer.lastIndexOf('\n\n');
        if (lastDoubleNewline === -1) continue;

        const completePart = buffer.slice(0, lastDoubleNewline + 2);
        buffer = buffer.slice(lastDoubleNewline + 2);

        const events = parseSSEEvents(completePart);
        for (const { event, data } of events) {
          dispatchEvent(event, data, callbacks);
          if (event === 'done' || event === 'error') {
            isDone = true;
          }
        }
      }

      // 处理缓冲区中剩余数据
      if (buffer.trim()) {
        const events = parseSSEEvents(buffer);
        for (const { event, data } of events) {
          dispatchEvent(event, data, callbacks);
          if (event === 'done' || event === 'error') {
            isDone = true;
          }
        }
      }

      // 如果流结束但没收到 done 事件，尝试重连
      if (!isDone && !controller.signal.aborted) {
        maybeRetry();
      }
    } catch (err: unknown) {
      if (err instanceof Error && err.name === 'AbortError') return;

      const message = err instanceof Error ? err.message : 'Connection failed';

      if (!controller.signal.aborted) {
        maybeRetry(message);
      }
    }
  }

  function maybeRetry(errorMsg?: string) {
    if (retryCount >= opts.maxRetries || controller.signal.aborted) {
      callbacks.onError(errorMsg || 'Connection lost after max retries');
      return;
    }

    retryCount++;
    const delay = opts.baseDelay * Math.pow(2, retryCount - 1);
    callbacks.onReconnecting?.(retryCount);
    console.warn(`[SSE] Reconnecting (attempt ${retryCount}) in ${delay}ms...`);

    setTimeout(() => {
      if (!controller.signal.aborted) {
        connect();
      }
    }, delay);
  }

  connect();
  return controller;
}
