import { Brain } from 'lucide-react';

/**
 * Separates a model's reasoning from its final answer.
 * Handles "<think>...</think>answer", a lone "...reasoning</think>answer" (some servers omit the opening tag),
 * and a reasoning block that is still being streamed ("<think>partial...").
 */
export function splitThinking(content = '', streaming = false) {
  const text = content || '';
  const open = text.search(/<think(?:ing)?>/i);
  const close = text.search(/<\/think(?:ing)?>/i);

  if (close !== -1) {
    const before = text.slice(0, close).replace(/<think(?:ing)?>/gi, '');
    const after = text.slice(close).replace(/^<\/think(?:ing)?>/i, '');
    return { thinking: before.trim(), answer: after.trim(), thinkingActive: false };
  }
  if (open !== -1) {
    const reasoning = text.slice(open).replace(/^<think(?:ing)?>/i, '');
    const head = text.slice(0, open).trim();
    if (streaming) return { thinking: reasoning.trim(), answer: head, thinkingActive: true };
    // stream ended without a closing tag: show it rather than hide the whole reply
    return { thinking: '', answer: (head + '\n' + reasoning).trim(), thinkingActive: false };
  }
  return { thinking: '', answer: text, thinkingActive: false };
}

/** Shown instead of any reasoning text: users only see that the assistant is working, never how it thinks. */
export default function ThinkingBlock({ active }) {
  if (!active) return null;
  return (
    <div className="flex items-center gap-2 py-1 text-[12px] text-[var(--text-muted)]">
      <Brain className="w-3.5 h-3.5 animate-pulse text-[var(--accent)]" />
      <span>Working on it…</span>
    </div>
  );
}
