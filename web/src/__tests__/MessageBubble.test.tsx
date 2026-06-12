import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MessageBubble } from '../components/MessageBubble';
import type { MessageData } from '../types';

describe('MessageBubble', () => {
  const mockMsg: MessageData = {
    agent_role: 'coder',
    msg_type: 'response',
    content: 'Hello world',
    claim: '',
    evidence: '',
    risk: '',
    next_step: '',
  };

  it('renders message content', () => {
    render(<MessageBubble msg={mockMsg} />);
    expect(screen.getByText(/Hello world/)).toBeInTheDocument();
  });

  it('renders role label', () => {
    render(<MessageBubble msg={mockMsg} />);
    expect(screen.getByText(/CODER/)).toBeInTheDocument();
  });

  it('renders system message differently', () => {
    const sysMsg: MessageData = { ...mockMsg, msg_type: 'system', agent_role: 'moderator', content: 'System info' };
    render(<MessageBubble msg={sysMsg} />);
    expect(screen.getByText(/System info/)).toBeInTheDocument();
  });

  it('shows evidence toggle when evidence present', () => {
    const msgWithEvidence: MessageData = {
      ...mockMsg,
      claim: 'Test claim',
      evidence: 'Test evidence',
      risk: '',
      next_step: '',
    };
    render(<MessageBubble msg={msgWithEvidence} />);
    expect(screen.getByText('Evidence Block')).toBeInTheDocument();
  });

  it('renders code blocks', () => {
    const codeMsg: MessageData = {
      ...mockMsg,
      content: 'Here is code:\n```python\nprint("hi")\n```\nEnd.',
    };
    render(<MessageBubble msg={codeMsg} />);
    expect(screen.getByText('python')).toBeInTheDocument();
    expect(screen.getByText('print("hi")')).toBeInTheDocument();
  });
});
