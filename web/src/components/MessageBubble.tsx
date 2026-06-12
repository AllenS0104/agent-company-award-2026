import { useState } from 'react';
import { ROLE_CONFIG, type MessageData } from '../types';
import { ChevronDown, ChevronRight } from 'lucide-react';

export function MessageBubble({ msg }: { msg: MessageData }) {
  const config = ROLE_CONFIG[msg.agent_role] ?? { emoji: '🤖', color: '#94a3b8', label: msg.agent_role };
  const isSystem = msg.msg_type === 'system';
  const hasEvidence = !!(msg.claim || msg.evidence || msg.risk || msg.next_step);
  const [evidenceOpen, setEvidenceOpen] = useState(false);

  if (isSystem) {
    return (
      <div className="my-4 flex justify-center">
        <div className="card px-5 py-1.5 rounded-full text-[11px] text-slate-500 max-w-lg text-center italic">
          <span className="text-slate-600 mr-1.5">—</span>
          {msg.content}
          <span className="text-slate-600 ml-1.5">—</span>
        </div>
      </div>
    );
  }

  // 简单的代码块检测和渲染
  const renderContent = (text: string) => {
    const parts = text.split(/(```[\s\S]*?```)/g);
    return parts.map((part, i) => {
      if (part.startsWith('```') && part.endsWith('```')) {
        const lines = part.slice(3, -3);
        const firstNewline = lines.indexOf('\n');
        const lang = firstNewline > 0 ? lines.slice(0, firstNewline).trim() : '';
        const code = firstNewline > 0 ? lines.slice(firstNewline + 1) : lines;
        return (
          <pre key={i} className="my-2 bg-black/30 rounded-lg p-3 overflow-x-auto border border-white/5">
            {lang && (
              <div className="text-[10px] text-slate-600 uppercase mb-1 font-mono">{lang}</div>
            )}
            <code className="text-[13px] text-emerald-300/80 font-mono leading-relaxed">{code}</code>
          </pre>
        );
      }
      return <span key={i}>{part}</span>;
    });
  };

  return (
    <div className="mb-4 flex gap-2 sm:gap-3 group hover:bg-white/[0.02] rounded-xl p-2 sm:p-3 -mx-2 sm:-mx-3 transition-all duration-200">
      {/* Avatar */}
      <div
        className="w-9 h-9 sm:w-11 sm:h-11 rounded-xl flex items-center justify-center text-lg sm:text-xl shrink-0 shadow-md transition-transform duration-200 group-hover:scale-105 speaking"
        style={{
          background: 'linear-gradient(135deg, ' + config.color + '10, ' + config.color + '22)',
          border: '1px solid ' + config.color + '30',
          boxShadow: '0 4px 12px ' + config.color + '08',
        }}
      >
        {config.emoji}
      </div>

      {/* Content */}
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 mb-1.5 flex-wrap">
          <span className="chip text-xs" style={{ backgroundColor: config.color + '10', color: config.color, border: '1px solid ' + config.color + '18' }}>
            {config.emoji} {config.label.toUpperCase()}
          </span>
          <span className="chip bg-white/5 text-slate-600">
            {msg.msg_type}
          </span>
          {/* Provenance badge — 模型来源证明 */}
          {msg.provenance_model && (
            <span className="chip bg-emerald-500/5 text-emerald-500/70 border border-emerald-500/10 text-[10px] font-mono" title={
              `Provider: ${msg.provenance_provider}\nModel: ${msg.provenance_model}\nRequest ID: ${msg.provenance_request_id || 'N/A'}\nLatency: ${msg.provenance_latency_ms || 0}ms\nTokens: ${msg.provenance_tokens || 0}`
            }>
              ✓ {msg.provenance_model}{msg.provenance_latency_ms ? ` · ${msg.provenance_latency_ms}ms` : ''}{msg.provenance_tokens ? ` · ${msg.provenance_tokens}t` : ''}
            </span>
          )}
        </div>

        <div className="text-sm sm:text-[15px] text-slate-300 whitespace-pre-wrap leading-relaxed">
          {renderContent(msg.content)}
        </div>

        {/* Collapsible evidence block */}
        {hasEvidence && (
          <div className="mt-2">
            <button
              onClick={() => setEvidenceOpen(!evidenceOpen)}
              className="flex items-center gap-1 text-[12px] text-slate-500 hover:text-slate-400 transition-colors cursor-pointer"
            >
              {evidenceOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
              <span className="font-medium">Evidence Block</span>
              {!evidenceOpen && msg.claim && (
                <span className="text-slate-600 truncate max-w-xs ml-1">— {msg.claim.slice(0, 60)}</span>
              )}
            </button>
            {evidenceOpen && (
              <div className="mt-1.5 text-[13px] space-y-1.5 pl-4 border-l rounded-r-xl bg-white/[0.02] py-2.5 pr-3 animate-in fade-in duration-200"
                style={{ borderColor: config.color + '40' }}>
                {msg.claim && <p className="text-slate-400"><span className="text-slate-500 font-medium">📌 Claim:</span> {msg.claim}</p>}
                {msg.evidence && <p className="text-slate-400"><span className="text-slate-500 font-medium">📊 Evidence:</span> {msg.evidence}</p>}
                {msg.risk && <p className="text-amber-400/70"><span className="text-slate-500 font-medium">⚠️ Risk:</span> {msg.risk}</p>}
                {msg.next_step && <p className="text-slate-400"><span className="text-slate-500 font-medium">➡️ Next:</span> {msg.next_step}</p>}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
