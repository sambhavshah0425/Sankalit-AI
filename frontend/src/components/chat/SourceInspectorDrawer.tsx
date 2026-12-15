import React, { useEffect, useState } from 'react';
import {
  X,
  FileText,
  Copy,
  Check,
  Sparkle,
  ArrowSquareOut,
  ShieldCheck,
} from '@phosphor-icons/react';
import type { SourceCitation } from '../../types/chat';

interface SourceInspectorDrawerProps {
  citation: SourceCitation;
  onClose: () => void;
  onQueryExcerpt?: (text: string) => void;
}

export const SourceInspectorDrawer: React.FC<SourceInspectorDrawerProps> = ({
  citation,
  onClose,
  onQueryExcerpt,
}) => {
  const [copied, setCopied] = useState(false);

  // Close on Escape key
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  const handleCopy = () => {
    if (!citation.content) return;
    navigator.clipboard.writeText(citation.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const similarityPercent = citation.similarity !== undefined
    ? Math.round(citation.similarity * 100)
    : null;

  return (
    <>
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/60 backdrop-blur-xs z-40 transition-opacity animate-message-in"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* Slide-out Drawer */}
      <aside
        className="fixed top-0 right-0 bottom-0 w-full sm:w-[480px] md:w-[540px] bg-[#1E1E1E] border-l border-[#383838] shadow-2xl z-50 flex flex-col animate-message-in font-sans"
        role="dialog"
        aria-label="Source Inspector Drawer"
      >
        {/* Drawer Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-[#333333] bg-[#242424]/90 flex-shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-[#F5A623]/15 border border-[#F5A623]/30 flex items-center justify-center text-[#F5A623] flex-shrink-0">
              <FileText size={18} weight="fill" />
            </div>
            <div className="min-w-0">
              <h3 className="text-sm font-bold text-[#FFFFFF] truncate">
                Source Inspector
              </h3>
              <p className="text-[11px] text-[#8E8E93] truncate">
                Verified Document Excerpt
              </p>
            </div>
          </div>

          <button
            onClick={onClose}
            type="button"
            className="p-1.5 rounded-lg text-[#8E8E93] hover:text-[#FFFFFF] hover:bg-[#333333] transition-colors cursor-pointer"
            title="Close source inspector (Esc)"
          >
            <X size={18} />
          </button>
        </div>

        {/* Document Metadata Bar */}
        <div className="px-5 py-3.5 bg-[#222222] border-b border-[#303030] flex flex-wrap items-center gap-2 text-xs flex-shrink-0">
          {similarityPercent !== null && (
            <span className="flex items-center gap-1 font-technical text-[11px] font-semibold text-[#F7C05A] bg-[#F5A623]/15 px-2.5 py-1 rounded-md border border-[#F5A623]/30">
              <Sparkle size={12} weight="fill" />
              {similarityPercent}% Semantic Match
            </span>
          )}

          {citation.retrieval_method && (
            <span className="font-technical text-[11px] font-semibold text-[#52C41A] bg-[#52C41A]/10 px-2.5 py-1 rounded-md border border-[#52C41A]/20">
              {citation.retrieval_method === 'hybrid' ? '⚡ Hybrid BM25+Vector' : citation.retrieval_method.toUpperCase()}
            </span>
          )}

          <span className="font-technical text-[11px] text-[#E0E0E0] bg-[#2A2A2A] px-2.5 py-1 rounded-md border border-[#3A3A3A]">
            Chunk {citation.chunk_index}
          </span>

          {citation.domain_slug && (
            <span className="text-[11px] uppercase tracking-wider font-semibold text-[#8E8E93] bg-[#282828] px-2.5 py-1 rounded-md border border-[#3A3A3A]">
              {citation.domain_slug.replace('-', ' ')}
            </span>
          )}

          <span className="flex items-center gap-1 text-[11px] text-[#52C41A] bg-[#52C41A]/10 px-2 py-0.5 rounded border border-[#52C41A]/20 ml-auto">
            <ShieldCheck size={13} weight="fill" />
            Verified Company Evidence
          </span>
        </div>

        {/* Drawer Body - Scrollable Excerpt */}
        <div className="flex-1 overflow-y-auto px-5 py-5 space-y-4">
          {/* File details card */}
          <div className="p-3.5 rounded-lg bg-[#252525] border border-[#383838]">
            <div className="text-[11px] uppercase tracking-wider font-semibold text-[#7A7A7A] mb-1">
              Document Reference
            </div>
            <div className="text-sm font-semibold text-[#FFFFFF] break-all">
              {citation.filename}
            </div>
            {citation.document_title && citation.document_title !== citation.filename && (
              <div className="text-xs text-[#CCCCCC] mt-1">
                {citation.document_title}
              </div>
            )}
          </div>

          {/* Raw Excerpt Card */}
          <div className="space-y-2">
            <div className="text-[11px] uppercase tracking-wider font-semibold text-[#7A7A7A] flex items-center justify-between">
              <span>Original Document Text</span>
              <span className="text-[11px] text-[#666666] font-mono">
                {citation.content ? `${citation.content.length} chars` : 'Excerpt'}
              </span>
            </div>

            {citation.content ? (
              <div className="p-4 rounded-lg bg-[#181818] border-l-4 border-l-[#F5A623] border border-[#2E2E2E] shadow-inner">
                <p className="text-[14px] leading-[1.65] text-[#D4D4D4] whitespace-pre-wrap font-sans selection:bg-[#F5A623]/30">
                  {citation.content}
                </p>
              </div>
            ) : (
              <div className="p-4 rounded-lg bg-[#222222] border border-[#333333] text-center text-xs text-[#8E8E93]">
                Full raw text preview not available in offline cache for this chunk.
              </div>
            )}
          </div>
        </div>

        {/* Drawer Footer Actions */}
        <div className="p-4 border-t border-[#333333] bg-[#222222] flex items-center justify-between gap-3 flex-shrink-0">
          <button
            type="button"
            onClick={handleCopy}
            disabled={!citation.content}
            className="flex-1 flex items-center justify-center gap-1.5 px-3 py-2.5 rounded-lg bg-[#2C2C2C] hover:bg-[#383838] text-[#FFFFFF] text-xs font-medium border border-[#404040] transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {copied ? (
              <>
                <Check size={14} className="text-[#52C41A]" />
                <span className="text-[#52C41A]">Copied Excerpt</span>
              </>
            ) : (
              <>
                <Copy size={14} />
                <span>Copy Verbatim Excerpt</span>
              </>
            )}
          </button>

          {onQueryExcerpt && citation.content ? (
            <button
              type="button"
              onClick={() => {
                const text = citation.content || '';
                onQueryExcerpt(`Explain how this clause applies to our project: "${text.slice(0, 180)}..."`);
              }}
              className="flex items-center justify-center gap-1.5 px-3 py-2.5 rounded-lg bg-[#F5A623] hover:bg-[#F7C05A] text-[#1E1E1E] text-xs font-semibold transition-colors cursor-pointer"
              title="Ask AI to analyze this excerpt"
            >
              <ArrowSquareOut size={14} weight="bold" />
              <span>Ask About Excerpt</span>
            </button>
          ) : null}
        </div>
      </aside>
    </>
  );
};
