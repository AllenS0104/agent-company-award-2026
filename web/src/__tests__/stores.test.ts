import { describe, it, expect } from 'vitest';
import { useConfigStore } from '../stores/configStore';
import { useDiscussStore } from '../stores/discussStore';
import type { MessageData } from '../types';

describe('configStore', () => {
  it('has initial state', () => {
    const state = useConfigStore.getState();
    expect(state.isConfigured).toBeNull();
    expect(state.defaultProvider).toBe('github');
    expect(state.loading).toBe(false);
  });

  it('setConfigured updates state', () => {
    useConfigStore.getState().setConfigured(true);
    expect(useConfigStore.getState().isConfigured).toBe(true);
    // reset
    useConfigStore.setState({ isConfigured: null });
  });
});

describe('discussStore', () => {
  it('has initial state', () => {
    const state = useDiscussStore.getState();
    expect(state.messages).toEqual([]);
    expect(state.decision).toBeNull();
    expect(state.isStreaming).toBe(false);
  });

  it('addMessage appends to list', () => {
    const msg: MessageData = {
      agent_role: 'coder',
      msg_type: 'response',
      content: 'test',
      claim: '', evidence: '', risk: '', next_step: '',
    };
    useDiscussStore.getState().addMessage(msg);
    expect(useDiscussStore.getState().messages).toHaveLength(1);
    // reset
    useDiscussStore.getState().reset();
  });

  it('reset clears all state', () => {
    useDiscussStore.getState().addMessage({
      agent_role: 'coder', msg_type: 'response', content: 'x',
      claim: '', evidence: '', risk: '', next_step: '',
    });
    useDiscussStore.getState().setStreaming(true);
    useDiscussStore.getState().reset();
    expect(useDiscussStore.getState().messages).toHaveLength(0);
    expect(useDiscussStore.getState().isStreaming).toBe(false);
  });
});
