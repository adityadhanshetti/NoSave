import React, { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Copy, Check } from 'lucide-react';

function CodeBlock({ language, children }) {
  const [copied, setCopied] = useState(false);
  const codeString = String(children).replace(/\n$/, '');

  const handleCopy = () => {
    navigator.clipboard.writeText(codeString);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="relative my-3 rounded-[var(--r-md)] overflow-hidden bg-[var(--surface-2)] border border-[var(--border)] shadow-sm group">
      <div className="flex items-center justify-between px-3.5 py-1.5 bg-[var(--surface-3)] border-b border-[var(--border)] text-[10px] font-mono text-[var(--text-muted)]">
        <span className="uppercase">{language || 'code'}</span>
        <button
          onClick={handleCopy}
          className="flex items-center gap-1 hover:text-[var(--text)] transition-colors"
          title="Copy code"
        >
          {copied ? <Check className="w-3 h-3 text-[var(--success)]" /> : <Copy className="w-3 h-3" />}
          <span>{copied ? 'Copied' : 'Copy'}</span>
        </button>
      </div>
      <pre className="p-3.5 overflow-x-auto text-[11px] font-mono text-[var(--accent)] leading-relaxed">
        <code>{codeString}</code>
      </pre>
    </div>
  );
}

export default function MarkdownRenderer({ content }) {
  return (
    <div className="prose prose-invert max-w-none text-xs leading-relaxed font-sans text-[var(--text)]">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          code({ node, inline, className, children, ...props }) {
            const match = /language-(\w+)/.exec(className || '');
            if (!inline && (match || String(children).includes('\n'))) {
              return (
                <CodeBlock language={match ? match[1] : ''}>
                  {children}
                </CodeBlock>
              );
            }
            return (
              <code className="px-1.5 py-0.5 rounded-[var(--r-sm)] bg-[var(--surface-2)] border border-[var(--border)] font-mono text-[11px] text-[var(--accent)] font-medium">
                {children}
              </code>
            );
          },
          h1: ({ children }) => (
            <h1 className="text-base font-semibold text-[var(--text)] tracking-tight mt-4 mb-2 border-b border-[var(--border)] pb-1">
              {children}
            </h1>
          ),
          h2: ({ children }) => (
            <h2 className="text-sm font-semibold text-[var(--text)] tracking-tight mt-3 mb-1.5">
              {children}
            </h2>
          ),
          h3: ({ children }) => (
            <h3 className="text-xs font-semibold text-[var(--accent)] tracking-tight mt-2.5 mb-1 font-mono uppercase">
              {children}
            </h3>
          ),
          p: ({ children }) => <p className="mb-2.5 last:mb-0 leading-relaxed">{children}</p>,
          ul: ({ children }) => <ul className="list-disc list-inside mb-2.5 space-y-1">{children}</ul>,
          ol: ({ children }) => <ol className="list-decimal list-inside mb-2.5 space-y-1">{children}</ol>,
          li: ({ children }) => <li className="text-[var(--text)] leading-relaxed">{children}</li>,
          blockquote: ({ children }) => (
            <blockquote className="border-l-2 border-[var(--accent)] pl-3 my-2.5 italic text-[var(--text-muted)] bg-[var(--surface-2)] py-1 rounded-r-[var(--r-sm)]">
              {children}
            </blockquote>
          ),
          table: ({ children }) => (
            <div className="overflow-x-auto my-3 rounded-[var(--r-md)] border border-[var(--border)] shadow-sm">
              <table className="min-w-full divide-y divide-[var(--border)] text-[11px] font-mono">
                {children}
              </table>
            </div>
          ),
          thead: ({ children }) => <thead className="bg-[var(--surface-3)] text-[var(--text)] font-semibold">{children}</thead>,
          tbody: ({ children }) => <tbody className="divide-y divide-[var(--border)] bg-[var(--surface-1)]">{children}</tbody>,
          tr: ({ children }) => <tr className="hover:bg-[var(--surface-2)] transition-colors">{children}</tr>,
          th: ({ children }) => <th className="px-3 py-2 text-left text-[var(--text)]">{children}</th>,
          td: ({ children }) => <td className="px-3 py-2 text-[var(--text-muted)]">{children}</td>,
          a: ({ href, children }) => (
            <a
              href={href}
              target="_blank"
              rel="noopener noreferrer"
              className="text-[var(--accent)] hover:underline underline-offset-2 transition-colors font-medium"
            >
              {children}
            </a>
          ),
          hr: () => <hr className="my-3 border-[var(--border)]" />
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
