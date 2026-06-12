import { useState, useEffect } from 'react';
import { BarChart3, MessageSquare, Cpu, Clock, Zap } from 'lucide-react';

interface UsageByModel {
  provider: string;
  model: string;
  call_count: number;
  total_prompt: number;
  total_completion: number;
  total_tokens: number;
  avg_latency_ms: number;
}

interface UsageSummary {
  by_model: UsageByModel[];
  grand_total_tokens: number;
}

interface ThreadItem {
  id: string;
  topic: string;
  mode: string;
  status: string;
}

export function DashboardPage() {
  const [usage, setUsage] = useState<UsageSummary | null>(null);
  const [threads, setThreads] = useState<ThreadItem[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      fetch('/api/usage').then(r => r.json()).catch(() => ({ by_model: [], grand_total_tokens: 0 })),
      fetch('/api/threads').then(r => r.json()).catch(() => []),
    ]).then(([usageData, threadsData]) => {
      setUsage(usageData);
      setThreads(threadsData);
      setLoading(false);
    });
  }, []);

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full">
        <div className="animate-spin w-8 h-8 border-2 border-blue-500 border-t-transparent rounded-full" />
      </div>
    );
  }

  const totalCalls = usage?.by_model.reduce((s, m) => s + m.call_count, 0) ?? 0;
  const avgLatency = usage?.by_model.length
    ? Math.round(usage.by_model.reduce((s, m) => s + m.avg_latency_ms, 0) / usage.by_model.length)
    : 0;

  const modeDistribution: Record<string, number> = {};
  threads.forEach(t => {
    modeDistribution[t.mode] = (modeDistribution[t.mode] || 0) + 1;
  });

  return (
    <div className="h-full overflow-y-auto p-4 sm:p-6 space-y-4 sm:space-y-6">
      <h1 className="text-xl sm:text-2xl font-bold text-white flex items-center gap-2">
        <BarChart3 className="text-blue-400" size={28} />
        Dashboard
      </h1>

      {/* Summary Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        <StatCard
          icon={<MessageSquare size={20} />}
          label="Total Discussions"
          value={threads.length}
          color="blue"
        />
        <StatCard
          icon={<Zap size={20} />}
          label="LLM Calls"
          value={totalCalls}
          color="emerald"
        />
        <StatCard
          icon={<Cpu size={20} />}
          label="Total Tokens"
          value={formatNumber(usage?.grand_total_tokens ?? 0)}
          color="purple"
        />
        <StatCard
          icon={<Clock size={20} />}
          label="Avg Latency"
          value={`${avgLatency}ms`}
          color="amber"
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 sm:gap-6">
        {/* Token Usage by Model */}
        <div className="bg-slate-900/50 rounded-xl border border-white/5 p-5">
          <h2 className="text-sm font-semibold text-slate-400 uppercase tracking-wider mb-4">
            Token Usage by Model
          </h2>
          {usage?.by_model.length ? (
            <div className="space-y-3">
              {usage.by_model.map((m) => {
                const pct = usage.grand_total_tokens > 0
                  ? (m.total_tokens / usage.grand_total_tokens) * 100 : 0;
                return (
                  <div key={`${m.provider}/${m.model}`}>
                    <div className="flex justify-between text-sm mb-1">
                      <span className="text-slate-300 truncate">{m.model || m.provider}</span>
                      <span className="text-slate-500">{formatNumber(m.total_tokens)} tokens · {m.call_count} calls</span>
                    </div>
                    <div className="w-full h-2 bg-slate-800 rounded-full overflow-hidden">
                      <div
                        className="h-full bg-gradient-to-r from-blue-500 to-purple-500 rounded-full transition-all"
                        style={{ width: `${Math.max(pct, 2)}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="text-slate-600 text-sm italic">No usage data yet</p>
          )}
        </div>

        {/* Discussion Mode Distribution */}
        <div className="bg-slate-900/50 rounded-xl border border-white/5 p-5">
          <h2 className="text-sm font-semibold text-slate-400 uppercase tracking-wider mb-4">
            Discussion Modes
          </h2>
          {Object.keys(modeDistribution).length ? (
            <div className="space-y-3">
              {Object.entries(modeDistribution).map(([mode, count]) => {
                const pct = threads.length > 0 ? (count / threads.length) * 100 : 0;
                return (
                  <div key={mode}>
                    <div className="flex justify-between text-sm mb-1">
                      <span className="text-slate-300">{modeLabel(mode)}</span>
                      <span className="text-slate-500">{count} discussions</span>
                    </div>
                    <div className="w-full h-2 bg-slate-800 rounded-full overflow-hidden">
                      <div
                        className="h-full bg-gradient-to-r from-emerald-500 to-cyan-500 rounded-full transition-all"
                        style={{ width: `${Math.max(pct, 5)}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="text-slate-600 text-sm italic">No discussions yet</p>
          )}
        </div>
      </div>

      {/* Recent Discussions */}
      <div className="bg-slate-900/50 rounded-xl border border-white/5 p-5">
        <h2 className="text-sm font-semibold text-slate-400 uppercase tracking-wider mb-4">
          Recent Discussions
        </h2>
        {threads.length > 0 ? (
          <div className="space-y-2">
            {threads.slice(0, 10).map((t) => (
              <div key={t.id} className="flex items-center justify-between py-2 px-3 rounded-lg hover:bg-white/[0.03] transition-colors">
                <div className="flex items-center gap-3">
                  <span className="text-lg">{modeEmoji(t.mode)}</span>
                  <span className="text-sm text-slate-300 truncate max-w-md">{t.topic}</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-xs text-slate-600">{t.mode}</span>
                  <span className={`text-xs px-2 py-0.5 rounded-full ${
                    t.status === 'closed' ? 'bg-emerald-500/10 text-emerald-400' : 'bg-blue-500/10 text-blue-400'
                  }`}>
                    {t.status}
                  </span>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-slate-600 text-sm italic">No discussions yet — start one from the Discuss page!</p>
        )}
      </div>
    </div>
  );
}

function StatCard({ icon, label, value, color }: { icon: React.ReactNode; label: string; value: string | number; color: string }) {
  const colors: Record<string, string> = {
    blue: 'from-blue-500/10 to-blue-500/5 border-blue-500/20 text-blue-400',
    emerald: 'from-emerald-500/10 to-emerald-500/5 border-emerald-500/20 text-emerald-400',
    purple: 'from-purple-500/10 to-purple-500/5 border-purple-500/20 text-purple-400',
    amber: 'from-amber-500/10 to-amber-500/5 border-amber-500/20 text-amber-400',
  };
  return (
    <div className={`bg-gradient-to-br ${colors[color]} border rounded-xl p-4`}>
      <div className="flex items-center gap-2 mb-2 opacity-70">{icon}<span className="text-xs uppercase tracking-wider">{label}</span></div>
      <div className="text-2xl font-bold text-white">{value}</div>
    </div>
  );
}

function formatNumber(n: number): string {
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(1) + 'M';
  if (n >= 1_000) return (n / 1_000).toFixed(1) + 'K';
  return String(n);
}

function modeLabel(mode: string): string {
  const labels: Record<string, string> = {
    debate: 'Debate → Synthesize',
    pair_programming: 'Pair Programming',
    red_blue_team: 'Red/Blue Team',
    spec_first: 'Spec-First',
    tdd_loop: 'TDD Loop',
  };
  return labels[mode] || mode;
}

function modeEmoji(mode: string): string {
  const emojis: Record<string, string> = {
    debate: '⚔️', pair_programming: '👥', red_blue_team: '🔴🔵',
    spec_first: '📋', tdd_loop: '🔄',
  };
  return emojis[mode] || '💬';
}
