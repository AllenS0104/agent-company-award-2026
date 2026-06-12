/**
 * 讨论进度面板 — 实时展示讨论进行状态
 *
 * 解决 "一切都在后台，不透明" 的问题：
 * 让用户清晰看到：谁在说话、讨论到了哪一步、已经用了多少 token
 */
import { useEffect, useState } from 'react';
import { Loader2, Pause, Play, Square } from 'lucide-react';
import { ROLE_CONFIG, type MessageData } from '../types';
import { useTranslation } from 'react-i18next';

interface DiscussionProgressProps {
  messages: MessageData[];
  isLoading: boolean;
  threadId: string;
  maxRounds: number;
  mode: string;
}

// 根据消息流推断当前阶段
function inferPhase(messages: MessageData[]): {
  phase: string;
  phaseLabel: string;
  round: number;
  lastSpeaker: string;
  speakerCount: Record<string, number>;
  totalTokens: number;
} {
  const speakerCount: Record<string, number> = {};
  let round = 0;
  let phase = 'preparing';
  let lastSpeaker = '';
  let totalTokens = 0;

  for (const msg of messages) {
    const role = msg.agent_role;
    speakerCount[role] = (speakerCount[role] || 0) + 1;
    lastSpeaker = role;
    totalTokens += msg.provenance_tokens || 0;

    // 从系统消息推断轮次
    if (msg.msg_type === 'system' && msg.content.includes('第')) {
      const m = msg.content.match(/第(\d+)轮/);
      if (m) round = parseInt(m[1]);
    }
    if (msg.msg_type === 'system' && (msg.content.includes('Round') || msg.content.includes('round'))) {
      const m = msg.content.match(/[Rr]ound\s*(\d+)/);
      if (m) round = parseInt(m[1]);
    }
  }

  // 推断阶段
  const agentRoles = Object.keys(speakerCount).filter(r => r !== 'moderator' && r !== 'judge' && r !== 'planner');
  if (speakerCount['judge']) {
    phase = 'deciding';
  } else if (round > 0) {
    phase = 'challenging';
  } else if (agentRoles.length > 0) {
    phase = 'collecting';
  }

  const phaseLabels: Record<string, string> = {
    preparing: '🔄 Preparing...',
    collecting: '💡 Collecting perspectives',
    challenging: '⚔️ Challenge & debate',
    deciding: '⚖️ Making decision',
  };

  return { phase, phaseLabel: phaseLabels[phase] || phase, round, lastSpeaker, speakerCount, totalTokens };
}

// 预测下一个可能发言的 Agent
function predictNextSpeaker(messages: MessageData[], _mode: string): string | null {
  if (messages.length === 0) return 'moderator';
  const last = messages[messages.length - 1];

  // Debate 模式的典型顺序
  const debateOrder = ['moderator', 'idea', 'architect', 'coder', 'reviewer', 'architect', 'coder'];
  const lastIdx = debateOrder.lastIndexOf(last.agent_role);
  if (lastIdx >= 0 && lastIdx < debateOrder.length - 1) {
    return debateOrder[lastIdx + 1];
  }

  // 通用 fallback
  if (last.agent_role === 'moderator') return 'idea';
  if (last.agent_role === 'reviewer') return 'architect';
  return null;
}

export function DiscussionProgress({ messages, isLoading, threadId, maxRounds, mode }: DiscussionProgressProps) {
  const { t } = useTranslation();
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    if (!isLoading) return;
    const start = Date.now();
    const timer = setInterval(() => setElapsed(Math.floor((Date.now() - start) / 1000)), 1000);
    return () => clearInterval(timer);
  }, [isLoading]);

  const { phaseLabel, round, speakerCount, totalTokens } = inferPhase(messages);
  const nextSpeaker = isLoading ? predictNextSpeaker(messages, mode) : null;
  const nextConfig = nextSpeaker ? ROLE_CONFIG[nextSpeaker] : null;

  const agentRoles = Object.keys(speakerCount).filter(r => !['moderator', 'judge', 'planner'].includes(r));

  return (
    <div className="bg-slate-900/60 border border-white/5 rounded-xl px-4 py-3 space-y-3">
      {/* 顶部：阶段 + 轮次 + 时间 */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <span className="text-sm font-medium text-white">{phaseLabel}</span>
          {round > 0 && (
            <span className="text-xs text-slate-500 bg-white/5 px-2 py-0.5 rounded-full">
              Round {round}/{maxRounds}
            </span>
          )}
        </div>
        <div className="flex items-center gap-3 text-xs text-slate-600">
          <span>{messages.length} messages</span>
          {totalTokens > 0 && <span>{totalTokens.toLocaleString()} tokens</span>}
          {isLoading && <span>{Math.floor(elapsed / 60)}:{String(elapsed % 60).padStart(2, '0')}</span>}
        </div>
      </div>

      {/* Agent 参与度 timeline */}
      <div className="flex items-center gap-1.5 flex-wrap">
        {messages.map((msg, i) => {
          const cfg = ROLE_CONFIG[msg.agent_role];
          if (!cfg) return null;
          return (
            <div
              key={i}
              className="w-6 h-6 rounded-md flex items-center justify-center text-xs transition-all hover:scale-125 cursor-default"
              style={{
                backgroundColor: cfg.color + '15',
                border: `1px solid ${cfg.color}30`,
              }}
              title={`${cfg.label}: ${msg.content.slice(0, 80)}...`}
            >
              {cfg.emoji}
            </div>
          );
        })}

        {/* 正在思考的 Agent */}
        {isLoading && nextConfig && (
          <div className="flex items-center gap-1.5 ml-1">
            <div className="w-6 h-6 rounded-md flex items-center justify-center text-xs animate-pulse"
              style={{
                backgroundColor: nextConfig.color + '15',
                border: `1px solid ${nextConfig.color}40`,
                boxShadow: `0 0 8px ${nextConfig.color}20`,
              }}
            >
              {nextConfig.emoji}
            </div>
            <span className="text-xs text-slate-500 animate-pulse">
              {nextConfig.label} is thinking...
            </span>
          </div>
        )}

        {isLoading && !nextConfig && (
          <div className="flex items-center gap-1.5 ml-1">
            <Loader2 size={14} className="animate-spin text-indigo-400" />
            <span className="text-xs text-slate-500 animate-pulse">Processing...</span>
          </div>
        )}
      </div>

      {/* 控制按钮 — 始终可见 */}
      {isLoading && threadId && (
        <div className="flex items-center gap-2 pt-1 border-t border-white/5">
          <button
            onClick={() => fetch(`/api/discuss/pause/${threadId}`, { method: 'POST' })}
            className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-amber-500/10 border border-amber-500/15 text-amber-400 text-xs hover:bg-amber-500/20 transition-colors"
          >
            <Pause size={12} /> {t('discuss.pause')}
          </button>
          <button
            onClick={() => fetch(`/api/discuss/resume/${threadId}`, { method: 'POST' })}
            className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-500/10 border border-emerald-500/15 text-emerald-400 text-xs hover:bg-emerald-500/20 transition-colors"
          >
            <Play size={12} /> {t('discuss.resume')}
          </button>
          <button
            onClick={() => {
              fetch(`/api/discuss/stop/${threadId}`, { method: 'POST' });
            }}
            className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-red-500/10 border border-red-500/15 text-red-400 text-xs hover:bg-red-500/20 transition-colors"
          >
            <Square size={12} /> {t('discuss.stop')}
          </button>

          {/* Agent 参与统计 */}
          <div className="ml-auto flex items-center gap-2">
            {agentRoles.map(role => {
              const cfg = ROLE_CONFIG[role];
              if (!cfg) return null;
              return (
                <span key={role} className="text-[10px] text-slate-600"
                  title={`${cfg.label}: ${speakerCount[role]} messages`}>
                  {cfg.emoji} ×{speakerCount[role]}
                </span>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
