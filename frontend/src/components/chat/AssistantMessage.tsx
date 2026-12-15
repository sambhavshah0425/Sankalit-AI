import React, { useState } from 'react';
import {
  WarningCircle,
  Copy,
  Check,
  EnvelopeSimple,
  Table,
  Lightning,
  Sparkle,
  ArrowRight,
  FileText,
  ShieldCheck,
  CheckCircle,
  XCircle,
  CaretDown,
  CaretUp,
  ArrowSquareOut,
  DownloadSimple,
  FilePdf,
  FileDoc,
  SpinnerGap,
} from '@phosphor-icons/react';
import type { Message, ResponseMode } from '../../types/chat';
import { BrandMark } from '../common/BrandMark';
import { SourceReferences } from './SourceReferences';
import { useChat } from '../../context/ChatContext';
import { downloadExportFile } from '../../api/export';

interface AssistantMessageProps {
  message: Message;
}

export const AssistantMessage: React.FC<AssistantMessageProps> = ({ message }) => {
  const isInsufficient = message.retrieval_status === 'insufficient_context';
  const isGenerating = message.retrieval_status === 'generating';
  const { sendMessage, openCitation, activeSession, responseMode } = useChat();
  const [copied, setCopied] = useState(false);
  const [showGrounding, setShowGrounding] = useState(false);
  const [showClaims, setShowClaims] = useState(false);
  const [showExportMenu, setShowExportMenu] = useState(false);
  const [exportingFormat, setExportingFormat] = useState<'pdf' | 'docx' | 'markdown' | null>(null);

  const handleExport = async (format: 'pdf' | 'docx' | 'markdown') => {
    try {
      setExportingFormat(format);
      let queryText = activeSession?.title || 'Sankalit Knowledge Query';
      let exportMode = responseMode;
      if (activeSession) {
        const msgIdx = activeSession.messages.findIndex((m) => m.id === message.id);
        if (msgIdx > 0) {
          const priorMsg = activeSession.messages[msgIdx - 1];
          const isQuickActionText = (txt: string) => {
            const l = txt.trim().toLowerCase();
            return (
              l.startsWith('convert this response') ||
              l.startsWith('please restructure') ||
              l.startsWith('draft a client email') ||
              l.startsWith('please draft') ||
              l.startsWith('summarize this response') ||
              l.startsWith('please summarize')
            );
          };

          if (priorMsg && priorMsg.role === 'user') {
            const pLower = priorMsg.content.toLowerCase();
            if (pLower.includes('structured markdown') || pLower.startsWith('convert this response') || pLower.includes('comparison table')) {
              exportMode = 'table';
            } else if (pLower.includes('client email') || pLower.includes('technical communication email')) {
              exportMode = 'email';
            } else if (pLower.includes('executive brief') || pLower.startsWith('summarize')) {
              exportMode = 'executive';
            }
            if (isQuickActionText(priorMsg.content)) {
              // Walk back across any chained quick-action messages to find the original user topic
              for (let j = msgIdx - 2; j >= 0; j--) {
                const candidate = activeSession.messages[j];
                if (candidate.role === 'user' && !isQuickActionText(candidate.content)) {
                  queryText = candidate.content;
                  break;
                }
              }
            } else {
              queryText = priorMsg.content;
            }
          }
        }
      }

      await downloadExportFile(format, {
        query: queryText,
        content: message.content,
        sources: message.sources,
        grounding: message.grounding,
        response_mode: exportMode,
      });
      setShowExportMenu(false);
    } catch (err: any) {
      console.error('Export error:', err);
      alert(`Export failed: ${err.message || 'Unknown error'}`);
    } finally {
      setExportingFormat(null);
    }
  };

  // Split message content into main body and suggested follow-ups
  const extractFollowups = (rawContent: string): { mainText: string; followups: string[] } => {
    if (!rawContent) return { mainText: '', followups: [] };

    const markerRegex = /(?:^|\n)#{1,4}\s*Suggested Follow-?ups.*?\n/i;
    const match = rawContent.match(markerRegex);
    if (!match || match.index === undefined) {
      return { mainText: rawContent, followups: [] };
    }

    const mainText = rawContent.slice(0, match.index).trim();
    const followupsSection = rawContent.slice(match.index + match[0].length).trim();

    const followups: string[] = [];
    const lines = followupsSection.split('\n');
    for (const line of lines) {
      const trimmed = line.trim();
      const cleaned = trimmed.replace(/^(\d+[\.\)]\s*|[-*•]\s*)/, '').trim();
      if (cleaned.length > 5 && (cleaned.endsWith('?') || cleaned.length > 15)) {
        const cleanPrompt = cleaned.replace(/^\*\*|\*\*$/g, '').replace(/^["']|["']$/g, '').trim();
        followups.push(cleanPrompt);
      }
    }

    return { mainText, followups: followups.slice(0, 3) };
  };

  const { mainText, followups } = extractFollowups(message.content || '');

  const handleCopy = () => {
    if (!message.content) return;
    navigator.clipboard.writeText(message.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleQuickAction = (promptText: string, mode?: ResponseMode) => {
    sendMessage(promptText, mode, {
      content: mainText || message.content,
      sources: message.sources,
    });
  };

  // Parse and render markdown elements with high editorial quality
  const renderFormattedContent = (text: string) => {
    const lines = text.split('\n');
    const elements: React.ReactNode[] = [];
    let tableRows: string[][] = [];
    let inTable = false;

    const flushTable = (keyPrefix: number) => {
      if (tableRows.length > 0) {
        const headerRow = tableRows[0];
        const bodyRows = tableRows.slice(1);
        elements.push(
          <div key={`table-${keyPrefix}`} className="my-4 overflow-x-auto rounded-lg border border-[#3E3E3E] bg-[#1E1E1E]">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="bg-[#262626] border-b border-[#3E3E3E]">
                  {headerRow.map((col, cIdx) => (
                    <th key={cIdx} className="px-3.5 py-2.5 font-semibold text-[#FFFFFF] border-r border-[#3E3E3E] last:border-r-0">
                      {col.trim()}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-[#2A2A2A]">
                {bodyRows.map((row, rIdx) => (
                  <tr key={rIdx} className="hover:bg-[#252525] transition-colors">
                    {row.map((cell, cIdx) => (
                      <td key={cIdx} className="px-3.5 py-2 text-[#CCCCCC] border-r border-[#2A2A2A] last:border-r-0">
                        {renderInlineStyles(cell.trim())}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
        tableRows = [];
        inTable = false;
      }
    };

    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      const trimmed = line.trim();

      // Check for markdown table row
      if (trimmed.startsWith('|') && trimmed.endsWith('|')) {
        // Skip separator rows like |---|---|
        if (/^\|(\s*[-:]+\s*\|)+$/.test(trimmed)) {
          i++;
          continue;
        }
        const cells = trimmed.slice(1, -1).split('|');
        tableRows.push(cells);
        inTable = true;
        i++;
        continue;
      } else if (inTable) {
        flushTable(i);
      }

      // Empty line / paragraph break
      if (!trimmed) {
        elements.push(<div key={`spacer-${i}`} className="h-3" />);
        i++;
        continue;
      }

      // Blockquote
      if (trimmed.startsWith('> ')) {
        elements.push(
          <blockquote
            key={`quote-${i}`}
            className="my-3 pl-3.5 border-l-2 border-[#F5A623] italic text-[#C0C0C0] text-[15px]"
          >
            {renderInlineStyles(trimmed.slice(2))}
          </blockquote>
        );
        i++;
        continue;
      }

      // Headings (H1, H2, H3, H4)
      if (trimmed.startsWith('#### ')) {
        elements.push(
          <h5 key={`h5-${i}`} className="text-sm font-bold text-[#FFFFFF] mt-4 mb-1.5 tracking-tight">
            {trimmed.replace(/^####\s+/, '')}
          </h5>
        );
        i++;
        continue;
      }
      if (trimmed.startsWith('### ')) {
        elements.push(
          <h4 key={`h4-${i}`} className="text-[17px] font-bold text-[#FFFFFF] mt-5 mb-2 tracking-tight">
            {trimmed.replace(/^###\s+/, '')}
          </h4>
        );
        i++;
        continue;
      }
      if (trimmed.startsWith('## ')) {
        elements.push(
          <h3 key={`h3-${i}`} className="text-[19px] font-bold text-[#FFFFFF] mt-6 mb-2.5 tracking-tight">
            {trimmed.replace(/^##\s+/, '')}
          </h3>
        );
        i++;
        continue;
      }
      if (trimmed.startsWith('# ')) {
        elements.push(
          <h2 key={`h2-${i}`} className="text-[24px] font-bold text-[#FFFFFF] mt-2 mb-3 tracking-tight leading-tight">
            {trimmed.replace(/^#\s+/, '')}
          </h2>
        );
        i++;
        continue;
      }

      // Numbered List Items
      if (/^\d+[\.\)]\s+/.test(trimmed)) {
        const numMatch = trimmed.match(/^(\d+)[\.\)]\s+/);
        const num = numMatch ? numMatch[1] : '1';
        const rest = trimmed.replace(/^\d+[\.\)]\s+/, '');
        elements.push(
          <div key={`num-${i}`} className="flex items-start gap-2.5 py-[3px] pl-1">
            <span className="text-[#F5A623] font-mono font-semibold text-xs mt-1 select-none w-5 text-right flex-shrink-0">
              {num}.
            </span>
            <div className="flex-1 text-[#E0E0E0] text-[15.5px] leading-[1.6]">
              {renderInlineStyles(rest)}
            </div>
          </div>
        );
        i++;
        continue;
      }

      // Bullet List Items
      if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
        elements.push(
          <div key={`bullet-${i}`} className="flex items-start gap-3 py-[3px] pl-1">
            <span className="text-[#F5A623] text-sm leading-none mt-1.5 select-none">•</span>
            <div className="flex-1 text-[#E8E8E8] text-[15.5px] leading-[1.6]">
              {renderInlineStyles(trimmed.slice(2))}
            </div>
          </div>
        );
        i++;
        continue;
      }

      // Standard Paragraph
      elements.push(
        <p key={`p-${i}`} className="text-[15.5px] leading-[1.62] text-[#E0E0E0] py-[3px]">
          {renderInlineStyles(line)}
        </p>
      );
      i++;
    }

    if (inTable) {
      flushTable(lines.length);
    }

    return elements;
  };

  // Render **bold**, *italic*, `code`, and interactive [Source: ...] citation pills cleanly
  const renderInlineStyles = (content: string) => {
    const parts = content.split(/(\*\*.*?\*\*|\*.*?\*|`.*?`|\[(?:Source:[^\]]+|Chunk\s*\d+)\])/g);
    return parts.map((part, index) => {
      if (part.startsWith('**') && part.endsWith('**')) {
        return (
          <strong key={index} className="font-bold text-[#FFFFFF]">
            {part.slice(2, -2)}
          </strong>
        );
      }
      if (part.startsWith('*') && part.endsWith('*')) {
        return (
          <em key={index} className="italic text-[#E0E0E0]">
            {part.slice(1, -1)}
          </em>
        );
      }
      if (part.startsWith('`') && part.endsWith('`')) {
        return (
          <code
            key={index}
            className="px-1.5 py-0.5 rounded bg-[#202020] text-[#F7C05A] text-xs font-technical border border-[#333333]"
          >
            {part.slice(1, -1)}
          </code>
        );
      }
      if (part.startsWith('[') && part.endsWith(']') && (part.includes('Source:') || /\[Chunk\s*\d+\]/i.test(part))) {
        const cleanCitation = part.slice(1, -1);
        const chunkMatch = cleanCitation.match(/Chunk\s*(\d+)/i);
        const chunkNum = chunkMatch ? parseInt(chunkMatch[1], 10) : undefined;
        const fileMatch = cleanCitation.match(/Source:\s*([^,\]]+)/i);
        const rawFileName = fileMatch ? fileMatch[1].trim() : '';

        const sources = message.sources || [];
        const matched = sources.find((s) => {
          if (chunkNum !== undefined && s.chunk_index === chunkNum) {
            if (rawFileName && s.filename.toLowerCase().includes(rawFileName.toLowerCase())) {
              return true;
            }
            return true;
          }
          if (rawFileName && s.filename.toLowerCase().includes(rawFileName.toLowerCase())) {
            return true;
          }
          return false;
        }) || sources[0] || {
          filename: rawFileName || 'Source Document',
          chunk_index: chunkNum ?? 1,
          content: '',
        };

        return (
          <button
            key={index}
            type="button"
            onClick={() => openCitation(matched)}
            className="inline-flex items-center gap-1 mx-1 px-2 py-0.5 rounded text-[11px] font-technical font-medium bg-[#F5A623]/15 hover:bg-[#F5A623]/25 text-[#F7C05A] hover:text-[#FFFFFF] border border-[#F5A623]/30 hover:border-[#F5A623]/70 transition-all cursor-pointer align-baseline select-none"
            title={`Inspect verbatim source chunk in drawer (${matched.filename}, Chunk ${matched.chunk_index})`}
          >
            <FileText size={11} className="text-[#F5A623]" />
            <span>{cleanCitation}</span>
          </button>
        );
      }
      return part;
    });
  };

  return (
    <div className="w-full animate-message-in mb-9 last:mb-0">
      <div className="flex items-start gap-3.5">
        {/* Assistant identity mark */}
        <div className="w-[34px] h-[34px] rounded-[9px] bg-[#FFFFFF] flex items-center justify-center flex-shrink-0 mt-0.5 shadow-sm">
          <BrandMark size={13} variant="mark" />
        </div>

        <div className="flex-1 min-w-0">
          <div className="text-[14px] font-bold text-[#FFFFFF] mb-3 select-none flex items-center gap-2">
            <span>Sankalit Intelligence</span>
            {message.detected_domain && (
              <span className="text-[10px] uppercase tracking-wider font-semibold px-2 py-0.5 rounded bg-[#333333] text-[#A0A0A0]">
                {message.detected_domain.replace('-', ' ')}
              </span>
            )}
            {(message.model || message.model_tier) && (
              <span
                className={`text-[10px] font-technical font-semibold px-2 py-0.5 rounded border ${
                  (message.model && (message.model.includes('2.5') || message.model.includes('3b'))) ||
                  message.model_tier === 'deep'
                    ? 'bg-purple-950/40 text-purple-300 border-purple-800/40'
                    : 'bg-[#F5A623]/15 text-[#F7C05A] border-[#F5A623]/30'
                }`}
                title={
                  (message.model && (message.model.includes('2.5') || message.model.includes('3b'))) ||
                  message.model_tier === 'deep'
                    ? 'Generated by Deep Reasoning Tier (qwen2.5:3b)'
                    : 'Generated by Fast Tier (qwen3:1.7b)'
                }
              >
                {(message.model && (message.model.includes('2.5') || message.model.includes('3b'))) ||
                message.model_tier === 'deep'
                  ? '🧠 Deep (3B)'
                  : '⚡ Fast (1.7B)'}
              </span>
            )}
          </div>

          {/* Answer content */}
          <div className="max-w-[820px] text-[15.5px] leading-[1.62] text-[#E0E0E0] font-sans">
            {message.content ? (
              <>
                {renderFormattedContent(mainText)}
                {isGenerating && (
                  <span className="inline-block w-1.5 h-4 ml-1 bg-[#F5A623] animate-pulse align-middle" />
                )}
              </>
            ) : isGenerating ? (
              <span className="inline-flex items-center gap-2 text-xs text-[#8E8E93] animate-pulse py-1">
                <span className="w-1.5 h-1.5 rounded-full bg-[#F5A623]"></span>
                Synthesizing company knowledge...
              </span>
            ) : null}
          </div>

          {/* Insufficient context alert */}
          {isInsufficient && (
            <div className="mt-4 p-3 rounded-lg bg-[#F5A623]/10 border border-[#F5A623]/25 text-[13px] text-[#F7C05A] flex items-center gap-2.5 max-w-[820px]">
              <WarningCircle size={16} className="flex-shrink-0 text-[#F5A623]" />
              <span>
                The available company documents do not contain enough verified information in the
                knowledge base to answer this question with complete certainty.
              </span>
            </div>
          )}

          {/* Interactive Clickable Suggested Follow-up Chips */}
          {!isGenerating && followups.length > 0 && (
            <div className="mt-5 pt-3.5 border-t border-[#333333]/70 max-w-[820px]">
              <div className="text-[11px] uppercase tracking-wider font-semibold text-[#8E8E93] mb-2.5 flex items-center gap-1.5 select-none">
                <Sparkle size={13} className="text-[#F5A623]" weight="fill" />
                <span>Suggested Follow-ups</span>
              </div>
              <div className="flex flex-col sm:flex-row flex-wrap gap-2">
                {followups.map((q, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => sendMessage(q)}
                    className="text-left text-[13px] bg-[#222222] hover:bg-[#2A2A2A] text-[#CCCCCC] hover:text-[#FFFFFF] border border-[#3E3E3E] hover:border-[#F5A623] rounded-lg px-3 py-1.5 transition-all duration-150 flex items-center gap-2 group cursor-pointer"
                  >
                    <ArrowRight size={12} className="text-[#F5A623] group-hover:translate-x-0.5 transition-transform flex-shrink-0" />
                    <span>{q}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Quick Actions & Utilities Bar */}
          {!isGenerating && message.content && !isInsufficient && (
            <div className="mt-3.5 flex flex-wrap items-center gap-1.5 text-xs text-[#8E8E93] select-none max-w-[820px]">
              {/* Copy button */}
              <button
                type="button"
                onClick={handleCopy}
                className="flex items-center gap-1 px-2 py-1 rounded bg-[#202020] hover:bg-[#2A2A2A] hover:text-[#FFFFFF] border border-[#333333] transition-colors cursor-pointer"
                title="Copy response to clipboard"
              >
                {copied ? (
                  <>
                    <Check size={12} className="text-[#52C41A]" />
                    <span className="text-[#52C41A]">Copied</span>
                  </>
                ) : (
                  <>
                    <Copy size={12} />
                    <span>Copy</span>
                  </>
                )}
              </button>

              <span className="text-[#444444] mx-0.5">•</span>

              {/* Convert to Email */}
              <button
                type="button"
                onClick={() => handleQuickAction('Draft a client email based on this response.', 'email')}
                className="flex items-center gap-1 px-2 py-1 rounded bg-[#202020] hover:bg-[#2A2A2A] hover:text-[#FFFFFF] border border-[#333333] transition-colors cursor-pointer"
                title="Convert this answer into a ready-to-send client email draft"
              >
                <EnvelopeSimple size={12} className="text-[#F5A623]" />
                <span>Draft Email</span>
              </button>

              {/* Convert to Table */}
              <button
                type="button"
                onClick={() => handleQuickAction('Convert this response into a structured Markdown table.', 'table')}
                className="flex items-center gap-1 px-2 py-1 rounded bg-[#202020] hover:bg-[#2A2A2A] hover:text-[#FFFFFF] border border-[#333333] transition-colors cursor-pointer"
                title="Restructure this answer into a clean Markdown table"
              >
                <Table size={12} className="text-[#F5A623]" />
                <span>Table</span>
              </button>

              {/* Summarize */}
              <button
                type="button"
                onClick={() => handleQuickAction('Summarize this response into a 3-bullet executive brief.', 'executive')}
                className="flex items-center gap-1 px-2 py-1 rounded bg-[#202020] hover:bg-[#2A2A2A] hover:text-[#FFFFFF] border border-[#333333] transition-colors cursor-pointer"
                title="Summarize into 3 executive bullet points"
              >
                <Lightning size={12} className="text-[#F5A623]" />
                <span>Summary</span>
              </button>

              <span className="text-[#444444] mx-0.5">•</span>

              {/* Professional Export Dropdown */}
              <div className="relative inline-block text-left">
                <button
                  type="button"
                  onClick={() => setShowExportMenu(!showExportMenu)}
                  disabled={exportingFormat !== null}
                  className="flex items-center gap-1 px-2 py-1 rounded bg-[#202020] hover:bg-[#2A2A2A] hover:text-[#FFFFFF] border border-[#333333] transition-colors cursor-pointer select-none"
                  title="Export response to PDF, Word (.docx), or Markdown (.md)"
                >
                  {exportingFormat ? (
                    <SpinnerGap size={12} className="animate-spin text-[#F5A623]" />
                  ) : (
                    <DownloadSimple size={12} className="text-[#F5A623]" />
                  )}
                  <span>{exportingFormat ? `Exporting ${exportingFormat.toUpperCase()}...` : 'Export'}</span>
                  <CaretDown size={10} className={`transition-transform duration-150 ${showExportMenu ? 'rotate-180' : ''}`} />
                </button>

                {showExportMenu && (
                  <div className="absolute left-0 bottom-full mb-1.5 w-48 rounded-lg bg-[#242424] border border-[#3E3E3E] shadow-2xl py-1 z-30 animate-message-in">
                    <button
                      type="button"
                      onClick={() => handleExport('pdf')}
                      className="w-full text-left px-3 py-1.5 text-xs text-[#E0E0E0] hover:text-[#FFFFFF] hover:bg-[#2F2F2F] flex items-center gap-2 cursor-pointer transition-colors"
                    >
                      <FilePdf size={14} className="text-[#FF4D4F] flex-shrink-0" />
                      <div className="flex flex-col">
                        <span className="font-medium text-[#FFFFFF]">Export PDF</span>
                        <span className="text-[10px] text-[#8E8E93]">Branded report & citations</span>
                      </div>
                    </button>

                    <button
                      type="button"
                      onClick={() => handleExport('docx')}
                      className="w-full text-left px-3 py-1.5 text-xs text-[#E0E0E0] hover:text-[#FFFFFF] hover:bg-[#2F2F2F] flex items-center gap-2 cursor-pointer transition-colors"
                    >
                      <FileDoc size={14} className="text-[#1890FF] flex-shrink-0" />
                      <div className="flex flex-col">
                        <span className="font-medium text-[#FFFFFF]">Export Word (.docx)</span>
                        <span className="text-[10px] text-[#8E8E93]">Formatted executive doc</span>
                      </div>
                    </button>

                    <button
                      type="button"
                      onClick={() => handleExport('markdown')}
                      className="w-full text-left px-3 py-1.5 text-xs text-[#E0E0E0] hover:text-[#FFFFFF] hover:bg-[#2F2F2F] flex items-center gap-2 cursor-pointer transition-colors"
                    >
                      <FileText size={14} className="text-[#52C41A] flex-shrink-0" />
                      <div className="flex flex-col">
                        <span className="font-medium text-[#FFFFFF]">Export Markdown (.md)</span>
                        <span className="text-[10px] text-[#8E8E93]">Clean documentation file</span>
                      </div>
                    </button>
                  </div>
                )}
              </div>

              {/* Single-click Evidence Grounding toggle */}
              {message.grounding && message.grounding.verifiable_claims_count > 0 && (
                <>
                  <span className="text-[#444444] mx-0.5">•</span>
                  <button
                    type="button"
                    onClick={() => setShowGrounding(!showGrounding)}
                    className={`flex items-center gap-1 px-2 py-1 rounded border transition-colors cursor-pointer ${
                      showGrounding
                        ? 'bg-[#52C41A]/15 text-[#52C41A] border-[#52C41A]/40'
                        : 'bg-[#202020] hover:bg-[#2A2A2A] hover:text-[#FFFFFF] border-[#333333]'
                    }`}
                    title="View evidence grounding and claim-by-claim verification"
                  >
                    <ShieldCheck size={12} weight={showGrounding ? 'fill' : 'regular'} className="text-[#52C41A]" />
                    <span>Grounding</span>
                  </button>
                </>
              )}
            </div>
          )}

          {/* On-Demand Claim-Level Evidence Grounding Engine Summary & Inspector */}
          {!isGenerating && !isInsufficient && showGrounding && message.grounding && message.grounding.verifiable_claims_count > 0 && (
            <div className="mt-3 p-3.5 rounded-lg bg-[#202020] border border-[#383838] max-w-[820px] transition-all select-none animate-message-in">
              <div className="flex flex-wrap items-center justify-between gap-2.5">
                <div className="flex items-center gap-2">
                  <ShieldCheck size={18} weight="fill" className="text-[#52C41A]" />
                  <span className="text-xs font-bold text-[#FFFFFF] tracking-wide">
                    Evidence Grounding
                  </span>
                  {message.grounding.grounding_score !== null && (
                    <span className="text-[11px] font-technical font-semibold px-2 py-0.5 rounded bg-[#52C41A]/15 text-[#52C41A] border border-[#52C41A]/30">
                      {message.grounding.grounding_score}% Grounded
                    </span>
                  )}
                </div>

                {/* Claim Count Badges */}
                <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-technical">
                  <span className="flex items-center gap-1 px-2 py-0.5 rounded bg-[#52C41A]/10 text-[#52C41A] border border-[#52C41A]/20">
                    <CheckCircle size={12} weight="bold" />
                    {message.grounding.supported_count} Supported
                  </span>
                  {message.grounding.partially_supported_count > 0 && (
                    <span className="flex items-center gap-1 px-2 py-0.5 rounded bg-[#F5A623]/10 text-[#F7C05A] border border-[#F5A623]/25">
                      ~ {message.grounding.partially_supported_count} Partial
                    </span>
                  )}
                  {message.grounding.unsupported_count > 0 && (
                    <span className="flex items-center gap-1 px-2 py-0.5 rounded bg-[#FF4D4F]/10 text-[#FF4D4F] border border-[#FF4D4F]/25">
                      <XCircle size={12} weight="bold" />
                      {message.grounding.unsupported_count} Unsupported
                    </span>
                  )}
                  {message.grounding.contradicted_count > 0 && (
                    <span className="flex items-center gap-1 px-2 py-0.5 rounded bg-[#CF1322]/15 text-[#FF7875] border border-[#CF1322]/40 font-bold animate-pulse">
                      <WarningCircle size={12} weight="fill" />
                      {message.grounding.contradicted_count} Contradicted
                    </span>
                  )}

                  <button
                    type="button"
                    onClick={() => setShowClaims(!showClaims)}
                    className="flex items-center gap-1 ml-1 px-2.5 py-1 rounded-md bg-[#282828] hover:bg-[#333333] text-[#CCCCCC] hover:text-[#FFFFFF] border border-[#444444] text-[11px] font-medium transition-colors cursor-pointer"
                    title="Toggle claim-by-claim evidence breakdown"
                  >
                    <span>{showClaims ? 'Hide Claims' : `Inspect Claims (${message.grounding.claims.length})`}</span>
                    {showClaims ? <CaretUp size={12} /> : <CaretDown size={12} />}
                  </button>
                </div>
              </div>

              {/* Expandable Claims Inspector Drawer List */}
              {showClaims && (
                <div className="mt-3.5 pt-3 border-t border-[#333333] space-y-2.5 animate-message-in">
                  <div className="text-[11px] text-[#8E8E93] flex flex-wrap items-center justify-between gap-1">
                    <span>Individual Factual Claims & Evidence Verification:</span>
                    <span className="font-mono text-[10px] text-[#777777]">Score: (Supported + 0.5×Partial - Contradicted) / Verifiable</span>
                  </div>

                  {message.grounding.claims.map((claim) => {
                    const isSupp = claim.status === 'SUPPORTED';
                    const isPart = claim.status === 'PARTIALLY_SUPPORTED';
                    const isContra = claim.status === 'CONTRADICTED';
                    const isUnsupp = claim.status === 'UNSUPPORTED';

                    return (
                      <div
                        key={claim.claim_id}
                        className={`p-3 rounded-md border text-xs transition-all ${
                          isSupp
                            ? 'bg-[#181E19]/70 border-[#52C41A]/30'
                            : isPart
                            ? 'bg-[#211E16]/70 border-[#F5A623]/30'
                            : isContra
                            ? 'bg-[#271616]/80 border-[#CF1322]/50'
                            : isUnsupp
                            ? 'bg-[#231A1A]/60 border-[#FF4D4F]/30'
                            : 'bg-[#1E1E1E] border-[#333333]'
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2 mb-1.5">
                          <span className="font-medium text-[#FFFFFF] leading-snug">
                            "{claim.claim_text}"
                          </span>

                          <span
                            className={`flex-shrink-0 text-[10px] font-technical uppercase tracking-wider font-bold px-2 py-0.5 rounded border ${
                              isSupp
                                ? 'bg-[#52C41A]/15 text-[#52C41A] border-[#52C41A]/30'
                                : isPart
                                ? 'bg-[#F5A623]/15 text-[#F7C05A] border-[#F5A623]/30'
                                : isContra
                                ? 'bg-[#CF1322]/20 text-[#FF7875] border-[#CF1322]/50'
                                : isUnsupp
                                ? 'bg-[#FF4D4F]/15 text-[#FF4D4F] border-[#FF4D4F]/30'
                                : 'bg-[#333333] text-[#8E8E93] border-[#444444]'
                            }`}
                          >
                            {claim.status.replace('_', ' ')}
                          </span>
                        </div>

                        {/* Excerpt / Evidence details */}
                        {claim.relevant_excerpt && (
                          <div className="mt-1.5 pl-2.5 py-1.5 border-l-2 border-[#F5A623] bg-[#161616] rounded-r text-[#D4D4D4] text-[11.5px] leading-relaxed">
                            <span className="text-[#888888] font-mono mr-1">Corroborating Excerpt:</span>
                            {claim.relevant_excerpt}
                          </div>
                        )}

                        {isContra && claim.contradiction_details && (
                          <div className="mt-1.5 p-2 rounded bg-[#CF1322]/15 border border-[#CF1322]/30 text-[#FF7875] text-[11px]">
                            <strong>Conflict detected:</strong> {claim.contradiction_details}
                          </div>
                        )}

                        {isUnsupp && (
                          <div className="mt-1 text-[11px] text-[#FF4D4F]/80">
                            No company document in the retrieved context corroborates this factual assertion.
                          </div>
                        )}

                        {/* Source Document & Inspector Button */}
                        {claim.source_document && (
                          <div className="mt-2 pt-1 border-t border-[#333333]/50 flex items-center justify-between text-[11px] text-[#8E8E93]">
                            <span className="truncate text-[#AAAAAA] font-technical">
                              📄 {claim.source_document}
                              {claim.page_number && ` • Page ${claim.page_number}`}
                              {claim.chunk_index !== undefined && ` • Chunk ${claim.chunk_index}`}
                            </span>

                            <button
                              type="button"
                              onClick={() => {
                                openCitation({
                                  filename: claim.source_document || 'Source Document',
                                  chunk_index: claim.chunk_index ?? 0,
                                  similarity: claim.confidence,
                                  document_title: claim.document_title || claim.source_document || undefined,
                                  domain_slug: claim.domain_slug || undefined,
                                  content: claim.relevant_excerpt || '',
                                });
                              }}
                              className="inline-flex items-center gap-1 text-[#F5A623] hover:text-[#FFFFFF] transition-colors font-technical font-medium cursor-pointer"
                              title="Open verbatim chunk in Source Inspector Drawer"
                            >
                              <span>Inspect Source</span>
                              <ArrowSquareOut size={12} />
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* Sources + timestamp */}
          <div className="max-w-[820px]">
            <SourceReferences sources={message.sources || []} timestamp={message.timestamp} />
          </div>
        </div>
      </div>
    </div>
  );
};
