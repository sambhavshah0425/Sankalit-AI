import React, { useEffect, useRef, useState } from 'react';
import {
  PaperPlaneRight,
  Paperclip,
  Sparkle,
  EnvelopeSimple,
  Lightning,
  ShieldCheck,
  FolderSimple,
  Books,
  Brain,
  Receipt,
  Scroll,
  Scales,
  ListChecks,
  Table,
  CaretDown,
  Check,
  X,
  Cpu,
} from '@phosphor-icons/react';
import { useChat } from '../../context/ChatContext';
import type { ResponseMode } from '../../types/chat';

interface MessageComposerProps {
  onSend: (message: string) => void;
  isGenerating: boolean;
  disabled?: boolean;
}

interface FormatModeConfig {
  id: ResponseMode;
  label: string;
  badgeCode?: string;
  category: 'General' | 'Proposals' | 'Engineering' | 'Executive';
  icon: React.ComponentType<any>;
  placeholder: string;
  directiveSummary: string;
}

const MODES: FormatModeConfig[] = [
  {
    id: 'auto',
    label: 'Auto Detect',
    category: 'General',
    icon: Sparkle,
    placeholder: 'Ask a question about Sankalit, operations, or technical standards...',
    directiveSummary: 'Smart automatic format detection based on your question.',
  },
  {
    id: 'commercial',
    label: 'Commercial Proposal',
    badgeCode: 'CPR-001',
    category: 'Proposals',
    icon: Receipt,
    placeholder: 'Enter client & project scope to draft Commercial Proposal (Covering letter to Shri...Ji, value points, scope table, INR fee, 5 milestones, terms)...',
    directiveSummary: 'Full 6-part proposal: Covering letter ("Shri ... Ji"), 5-7 Value points, Scope table, Fee in INR, 100% Milestones (10/20/30/25/15), and Terms Summary.',
  },
  {
    id: 'technical',
    label: 'Technical Proposal',
    badgeCode: 'PRP-001',
    category: 'Proposals',
    icon: Scroll,
    placeholder: 'Enter client & project scope to draft Technical Proposal (8-section methodology, project understanding, team, assumptions, QA)...',
    directiveSummary: '8-section technical methodology: Project understanding, engineering approach, team governance, mandatory site assumptions, benchmarks, and QA.',
  },
  {
    id: 'email',
    label: 'Transmittal Email',
    badgeCode: 'CCT-002',
    category: 'Proposals',
    icon: EnvelopeSimple,
    placeholder: 'Type client name and proposal topic to draft official transmittal email...',
    directiveSummary: 'Official Proposal Transmittal Email: "Shri ... Ji", attached proposal document codes, 30 days validity, and strict zero-pricing in body.',
  },
  {
    id: 'boq',
    label: 'BOQ / Schedule of Rates',
    badgeCode: 'BOQ-001',
    category: 'Engineering',
    icon: Table,
    placeholder: 'Specify equipment or system scope to generate itemized Bill of Quantities & Schedule of Rates table...',
    directiveSummary: 'Itemized Bill of Quantities table with Item No., Description & Specs, Make/Model, Qty, Unit, Unit Rate, and Total Amount in INR.',
  },
  {
    id: 'comparison',
    label: 'Comparison Matrix',
    category: 'Engineering',
    icon: Scales,
    placeholder: 'Compare two systems or technologies (e.g., BACnet vs Modbus, AODB vs RMS)...',
    directiveSummary: 'Side-by-side technical trade-off table comparing 2 or more options/systems, with pros/cons and an explicit, unhedged recommendation.',
  },
  {
    id: 'sop',
    label: 'SOP / Checklist',
    badgeCode: 'OPS-001',
    category: 'Engineering',
    icon: ListChecks,
    placeholder: 'Specify operational or engineering workflow to generate SOP with sign-off checklist...',
    directiveSummary: 'Step-by-step procedural workflow with prerequisites, sequential numbered instructions, and quality sign-off checkpoints.',
  },
  {
    id: 'specs',
    label: 'Technical Spec Sheet',
    category: 'Engineering',
    icon: Cpu,
    placeholder: 'Ask for hardware specs, technical parameters, or node configurations...',
    directiveSummary: 'Structured engineering spec sheet: Parameter, Value, Specification, Remarks, and Power/Cooling prerequisites.',
  },
  {
    id: 'executive',
    label: 'Executive Brief',
    category: 'Executive',
    icon: Lightning,
    placeholder: 'Ask for an executive summary or strategic decision brief...',
    directiveSummary: 'Concise executive briefing: 1-2 sentence takeaway, 3-4 strategic bullets, and operational/commercial risk impact.',
  },
  {
    id: 'compliance',
    label: 'Compliance Audit',
    category: 'Executive',
    icon: ShieldCheck,
    placeholder: 'Query standards compliance (BCAS, ICAO, NBC, SLAs)...',
    directiveSummary: 'Regulatory compliance audit: Verdict (Compliant/Non-Compliant/Conditional), clause reference, findings, and required rectifications.',
  },
];

export const MessageComposer: React.FC<MessageComposerProps> = ({
  onSend,
  isGenerating,
  disabled = false,
}) => {
  const {
    responseMode,
    setResponseMode,
    selectedDomain,
    setSelectedDomain,
    availableDomains,
    modelTier,
    setModelTier,
  } = useChat();
  const [content, setContent] = useState('');
  const [isScopeOpen, setIsScopeOpen] = useState(false);
  const [isFormatOpen, setIsFormatOpen] = useState(false);
  const [scopeSearch, setScopeSearch] = useState('');

  const scopeRef = useRef<HTMLDivElement>(null);
  const formatRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // Close dropdowns on outside click
  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      const target = event.target as Node;
      if (scopeRef.current && !scopeRef.current.contains(target)) {
        setIsScopeOpen(false);
      }
      if (formatRef.current && !formatRef.current.contains(target)) {
        setIsFormatOpen(false);
      }
    }
    document.addEventListener('click', handleClickOutside);
    return () => document.removeEventListener('click', handleClickOutside);
  }, []);

  // Auto-resize textarea height smoothly
  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = '0px';
      const scrollHeight = textareaRef.current.scrollHeight;
      textareaRef.current.style.height = `${Math.min(Math.max(scrollHeight, 24), 160)}px`;
    }
  }, [content]);

  const handleSubmit = () => {
    if (!content.trim() || isGenerating || disabled) return;
    onSend(content.trim());
    setContent('');
    if (textareaRef.current) {
      textareaRef.current.style.height = '24px';
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  const currentModeConfig = MODES.find((m) => m.id === responseMode) || MODES[0];
  const CurrentModeIcon = currentModeConfig.icon;

  const placeholderText = selectedDomain
    ? `Ask a question scoped to ${selectedDomain.name}...`
    : currentModeConfig.placeholder;
  const canSend = content.trim().length > 0 && !isGenerating && !disabled;

  // Filter available domains based on search
  const filteredDomains = availableDomains.filter((d) =>
    d.name.toLowerCase().includes(scopeSearch.toLowerCase())
  );

  return (
    <div className="w-full px-4 sm:px-6 pb-6 pt-2 bg-gradient-to-t from-[#202020] via-[#202020]/95 to-transparent absolute bottom-0 left-0 right-0 z-30">
      <div className="chat-reading-container">
        {/* Unified Sleek Control Bar (Single Line like GPT / Claude) */}
        <div className="flex items-center justify-between gap-2 mb-2 select-none relative z-30">
          {/* Left Controls: Model Pill + Scope Selector + Format Selector */}
          <div className="flex items-center gap-2 flex-wrap">
            {/* 1. Model Segmented Switcher */}
            <div className="flex items-center bg-[#181818] border border-[#333333] p-0.5 rounded-lg text-xs flex-shrink-0 shadow-inner">
              <button
                type="button"
                onClick={() => setModelTier('fast')}
                className={`flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium transition-all cursor-pointer ${modelTier === 'fast'
                    ? 'bg-[#2A2A2A] text-[#F7C05A] shadow-sm font-semibold'
                    : 'text-[#8E8E93] hover:text-[#D4D4D4]'
                  }`}
                title="Fast Tier (qwen3:1.7b): Instant ~18-24 t/s generation. Best for rapid drafting."
              >
                <Lightning size={13} weight={modelTier === 'fast' ? 'fill' : 'regular'} className={modelTier === 'fast' ? 'text-[#F5A623]' : ''} />
                <span>Fast</span>
                <span className={`text-[10px] px-1 py-0.2 rounded font-technical ${modelTier === 'fast' ? 'bg-[#F5A623]/20 text-[#F7C05A]' : 'bg-[#222222] text-[#666666]'}`}>1.7B</span>
              </button>

              <button
                type="button"
                onClick={() => setModelTier('deep')}
                className={`flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium transition-all cursor-pointer ${modelTier === 'deep'
                    ? 'bg-purple-950/60 text-purple-300 border border-purple-500/40 shadow-sm font-semibold'
                    : 'text-[#8E8E93] hover:text-[#D4D4D4]'
                  }`}
                title="Deep Reasoning Tier (qwen2.5:3b): Analytical synthesis (~6-8 t/s). Best for deep compliance & technical audits."
              >
                <Brain size={13} weight={modelTier === 'deep' ? 'fill' : 'regular'} className={modelTier === 'deep' ? 'text-purple-400' : ''} />
                <span>Deep</span>
                <span className={`text-[10px] px-1 py-0.2 rounded font-technical ${modelTier === 'deep' ? 'bg-purple-900/40 text-purple-300' : 'bg-[#222222] text-[#666666]'}`}>3B</span>
              </button>
            </div>

            <div className="h-4 w-[1px] bg-[#333333] hidden sm:block flex-shrink-0" />

            {/* 2. Knowledge Scope Dropdown */}
            <div className="relative flex-shrink-0 z-40" ref={scopeRef}>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  setIsScopeOpen((prev) => !prev);
                  setIsFormatOpen(false);
                }}
                className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium transition-all cursor-pointer border ${selectedDomain
                    ? 'bg-[#F5A623]/15 border-[#F5A623] text-[#F7C05A] shadow-sm shadow-[#F5A623]/10 font-semibold'
                    : 'bg-[#181818] border-[#333333] text-[#A0A0A0] hover:text-[#FFFFFF] hover:border-[#444444]'
                  }`}
                title="Filter retrieval to a specific company knowledge domain"
              >
                {selectedDomain ? (
                  <FolderSimple size={13} weight="fill" className="text-[#F5A623]" />
                ) : (
                  <Books size={13} className="text-[#888888]" />
                )}
                <span className="truncate max-w-[130px]">
                  {selectedDomain ? selectedDomain.name : 'All Knowledge'}
                </span>
                {selectedDomain ? (
                  <span
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelectedDomain(null);
                    }}
                    className="hover:bg-[#F5A623]/30 rounded p-0.5 ml-0.5 text-[#F7C05A]"
                    title="Clear filter and query all documents"
                  >
                    <X size={11} weight="bold" />
                  </span>
                ) : (
                  <CaretDown size={11} className={`text-[#888888] transition-transform duration-150 ${isScopeOpen ? 'rotate-180' : ''}`} />
                )}
              </button>

              {/* Scope Dropdown Menu */}
              {isScopeOpen && (
                <div
                  onClick={(e) => e.stopPropagation()}
                  className="absolute left-0 bottom-full mb-2 w-64 rounded-xl bg-[#1C1C1C] border border-[#3A3A3A] shadow-2xl p-1.5 z-50 animate-message-in"
                >
                  <div className="px-2.5 py-1 text-[10.5px] font-bold uppercase tracking-wider text-[#777777] border-b border-[#2A2A2A] mb-1 flex items-center justify-between">
                    <span>Knowledge Scope</span>
                    <span className="text-[10px] font-normal text-[#555555]">
                      {availableDomains.length} domains
                    </span>
                  </div>

                  {availableDomains.length > 5 && (
                    <div className="px-1.5 mb-1.5">
                      <input
                        type="text"
                        value={scopeSearch}
                        onChange={(e) => setScopeSearch(e.target.value)}
                        placeholder="Search domains..."
                        className="w-full bg-[#141414] border border-[#303030] rounded-md px-2 py-1 text-xs text-[#FFFFFF] placeholder-[#666666] focus:outline-none focus:border-[#F5A623]"
                      />
                    </div>
                  )}

                  <div className="max-h-56 overflow-y-auto space-y-0.5 scrollbar-thin">
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedDomain(null);
                        setIsScopeOpen(false);
                      }}
                      className={`w-full text-left px-2.5 py-1.5 rounded-lg text-xs flex items-center justify-between transition-colors cursor-pointer ${selectedDomain === null
                          ? 'bg-[#F5A623]/15 text-[#F7C05A] font-medium'
                          : 'text-[#D4D4D4] hover:bg-[#252525] hover:text-[#FFFFFF]'
                        }`}
                    >
                      <div className="flex items-center gap-2">
                        <Books size={14} className={selectedDomain === null ? 'text-[#F5A623]' : 'text-[#888888]'} />
                        <span>All Company Documents</span>
                      </div>
                      {selectedDomain === null && <Check size={13} weight="bold" className="text-[#F5A623]" />}
                    </button>

                    {filteredDomains.map((dom) => {
                      const isActive = selectedDomain?.id === dom.id;
                      return (
                        <button
                          key={dom.id}
                          type="button"
                          onClick={() => {
                            setSelectedDomain(dom);
                            setIsScopeOpen(false);
                          }}
                          className={`w-full text-left px-2.5 py-1.5 rounded-lg text-xs flex items-center justify-between transition-colors cursor-pointer ${isActive
                              ? 'bg-[#F5A623]/15 text-[#F7C05A] font-medium'
                              : 'text-[#D4D4D4] hover:bg-[#252525] hover:text-[#FFFFFF]'
                            }`}
                        >
                          <div className="flex items-center gap-2 truncate pr-2">
                            <FolderSimple size={14} weight={isActive ? 'fill' : 'regular'} className={isActive ? 'text-[#F5A623]' : 'text-[#888888]'} />
                            <span className="truncate">{dom.name}</span>
                          </div>
                          {isActive && <Check size={13} weight="bold" className="text-[#F5A623] flex-shrink-0" />}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>

            {/* 3. Deliverable Standard / Format Dropdown */}
            <div className="relative flex-shrink-0 z-40" ref={formatRef}>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  setIsFormatOpen((prev) => !prev);
                  setIsScopeOpen(false);
                }}
                className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium transition-all cursor-pointer border ${responseMode !== 'auto'
                    ? 'bg-[#F5A623]/15 border-[#F5A623] text-[#F7C05A] shadow-sm shadow-[#F5A623]/10 font-semibold'
                    : 'bg-[#181818] border-[#333333] text-[#A0A0A0] hover:text-[#FFFFFF] hover:border-[#444444]'
                  }`}
                title="Select output deliverable template adhering to official Sankalit standards"
              >
                <CurrentModeIcon size={13} weight={responseMode !== 'auto' ? 'fill' : 'regular'} className={responseMode !== 'auto' ? 'text-[#F5A623]' : 'text-[#888888]'} />
                <span className="truncate max-w-[150px]">
                  {currentModeConfig.label}
                </span>
                {currentModeConfig.badgeCode && (
                  <span className={`text-[9px] px-1 py-0.2 rounded font-technical font-semibold ${responseMode !== 'auto' ? 'bg-[#F5A623] text-black' : 'bg-[#2A2A2A] text-[#888888]'
                    }`}>
                    {currentModeConfig.badgeCode}
                  </span>
                )}
                {responseMode !== 'auto' ? (
                  <span
                    onClick={(e) => {
                      e.stopPropagation();
                      setResponseMode('auto');
                    }}
                    className="hover:bg-[#F5A623]/30 rounded p-0.5 ml-0.5 text-[#F7C05A]"
                    title="Reset to Auto format detection"
                  >
                    <X size={11} weight="bold" />
                  </span>
                ) : (
                  <CaretDown size={11} className={`text-[#888888] transition-transform duration-150 ${isFormatOpen ? 'rotate-180' : ''}`} />
                )}
              </button>

              {/* Format Menu Dropdown */}
              {isFormatOpen && (
                <div
                  onClick={(e) => e.stopPropagation()}
                  className="absolute left-0 sm:left-auto sm:right-0 bottom-full mb-2 w-80 rounded-xl bg-[#1C1C1C] border border-[#3A3A3A] shadow-2xl p-2 z-50 animate-message-in"
                >
                  <div className="px-2.5 py-1 text-[10.5px] font-bold uppercase tracking-wider text-[#777777] border-b border-[#2A2A2A] mb-1.5 flex items-center justify-between">
                    <span>Deliverable Standards</span>
                    <span className="text-[10px] font-normal text-[#555555]">Sankalit Brand Rev 05</span>
                  </div>

                  <div className="max-h-72 overflow-y-auto space-y-1.5 scrollbar-thin pr-0.5">
                    {/* Category: General / Auto */}
                    <button
                      type="button"
                      onClick={() => {
                        setResponseMode('auto');
                        setIsFormatOpen(false);
                      }}
                      className={`w-full text-left p-2 rounded-lg text-xs flex items-start gap-2.5 transition-colors cursor-pointer ${responseMode === 'auto'
                          ? 'bg-[#F5A623]/15 text-[#F7C05A]'
                          : 'text-[#D4D4D4] hover:bg-[#252525] hover:text-[#FFFFFF]'
                        }`}
                    >
                      <Sparkle size={15} className={`mt-0.5 flex-shrink-0 ${responseMode === 'auto' ? 'text-[#F5A623]' : 'text-[#888888]'}`} />
                      <div className="min-w-0 flex-1">
                        <div className="font-semibold flex items-center justify-between">
                          <span>Auto Detect</span>
                        </div>
                        <div className="text-[11px] text-[#7A7A7A] mt-0.5">
                          Smart intent detection adapting directly to your prompt
                        </div>
                      </div>
                      {responseMode === 'auto' && <Check size={13} weight="bold" className="text-[#F5A623] mt-0.5 flex-shrink-0" />}
                    </button>

                    {/* Category: Client Proposals */}
                    <div className="pt-1 border-t border-[#2A2A2A]">
                      <div className="px-2 py-0.5 text-[9.5px] font-bold uppercase tracking-wider text-[#666666]">
                        Proposals & Client Transmittals
                      </div>
                      {MODES.filter((m) => m.category === 'Proposals').map((mode) => {
                        const Icon = mode.icon;
                        const isActive = responseMode === mode.id;
                        return (
                          <button
                            key={mode.id}
                            type="button"
                            onClick={() => {
                              setResponseMode(mode.id);
                              setIsFormatOpen(false);
                            }}
                            className={`w-full text-left p-2 rounded-lg text-xs flex items-start gap-2.5 transition-colors cursor-pointer mt-0.5 ${isActive
                                ? 'bg-[#F5A623]/15 text-[#F7C05A]'
                                : 'text-[#D4D4D4] hover:bg-[#252525] hover:text-[#FFFFFF]'
                              }`}
                          >
                            <Icon size={15} className={`mt-0.5 flex-shrink-0 ${isActive ? 'text-[#F5A623]' : 'text-[#888888]'}`} />
                            <div className="min-w-0 flex-1">
                              <div className="font-semibold flex items-center justify-between">
                                <span>{mode.label}</span>
                                {mode.badgeCode && (
                                  <span className={`text-[9px] px-1.5 py-0.2 rounded font-technical font-semibold ${isActive ? 'bg-[#F5A623] text-black' : 'bg-[#2E2E2E] text-[#999999]'
                                    }`}>
                                    {mode.badgeCode}
                                  </span>
                                )}
                              </div>
                              <div className="text-[10.5px] text-[#7A7A7A] line-clamp-1 mt-0.5">
                                {mode.directiveSummary}
                              </div>
                            </div>
                            {isActive && <Check size={13} weight="bold" className="text-[#F5A623] mt-0.5 flex-shrink-0" />}
                          </button>
                        );
                      })}
                    </div>

                    {/* Category: Engineering Deliverables */}
                    <div className="pt-1 border-t border-[#2A2A2A]">
                      <div className="px-2 py-0.5 text-[9.5px] font-bold uppercase tracking-wider text-[#666666]">
                        Engineering & Operations
                      </div>
                      {MODES.filter((m) => m.category === 'Engineering').map((mode) => {
                        const Icon = mode.icon;
                        const isActive = responseMode === mode.id;
                        return (
                          <button
                            key={mode.id}
                            type="button"
                            onClick={() => {
                              setResponseMode(mode.id);
                              setIsFormatOpen(false);
                            }}
                            className={`w-full text-left p-2 rounded-lg text-xs flex items-start gap-2.5 transition-colors cursor-pointer mt-0.5 ${isActive
                                ? 'bg-[#F5A623]/15 text-[#F7C05A]'
                                : 'text-[#D4D4D4] hover:bg-[#252525] hover:text-[#FFFFFF]'
                              }`}
                          >
                            <Icon size={15} className={`mt-0.5 flex-shrink-0 ${isActive ? 'text-[#F5A623]' : 'text-[#888888]'}`} />
                            <div className="min-w-0 flex-1">
                              <div className="font-semibold flex items-center justify-between">
                                <span>{mode.label}</span>
                                {mode.badgeCode && (
                                  <span className={`text-[9px] px-1.5 py-0.2 rounded font-technical font-semibold ${isActive ? 'bg-[#F5A623] text-black' : 'bg-[#2E2E2E] text-[#999999]'
                                    }`}>
                                    {mode.badgeCode}
                                  </span>
                                )}
                              </div>
                              <div className="text-[10.5px] text-[#7A7A7A] line-clamp-1 mt-0.5">
                                {mode.directiveSummary}
                              </div>
                            </div>
                            {isActive && <Check size={13} weight="bold" className="text-[#F5A623] mt-0.5 flex-shrink-0" />}
                          </button>
                        );
                      })}
                    </div>

                    {/* Category: Executive & Governance */}
                    <div className="pt-1 border-t border-[#2A2A2A]">
                      <div className="px-2 py-0.5 text-[9.5px] font-bold uppercase tracking-wider text-[#666666]">
                        Executive & Governance
                      </div>
                      {MODES.filter((m) => m.category === 'Executive').map((mode) => {
                        const Icon = mode.icon;
                        const isActive = responseMode === mode.id;
                        return (
                          <button
                            key={mode.id}
                            type="button"
                            onClick={() => {
                              setResponseMode(mode.id);
                              setIsFormatOpen(false);
                            }}
                            className={`w-full text-left p-2 rounded-lg text-xs flex items-start gap-2.5 transition-colors cursor-pointer mt-0.5 ${isActive
                                ? 'bg-[#F5A623]/15 text-[#F7C05A]'
                                : 'text-[#D4D4D4] hover:bg-[#252525] hover:text-[#FFFFFF]'
                              }`}
                          >
                            <Icon size={15} className={`mt-0.5 flex-shrink-0 ${isActive ? 'text-[#F5A623]' : 'text-[#888888]'}`} />
                            <div className="min-w-0 flex-1">
                              <div className="font-semibold flex items-center justify-between">
                                <span>{mode.label}</span>
                              </div>
                              <div className="text-[10.5px] text-[#7A7A7A] line-clamp-1 mt-0.5">
                                {mode.directiveSummary}
                              </div>
                            </div>
                            {isActive && <Check size={13} weight="bold" className="text-[#F5A623] mt-0.5 flex-shrink-0" />}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* Right Status Badge: Context Indicator */}
          <div className="hidden sm:flex items-center gap-1.5 text-[11px] text-[#666666] font-medium flex-shrink-0">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500/80 animate-pulse" />
            <span>Local AI Ready</span>
          </div>
        </div>

        {/* Active Template Minimalist Banner (Only when a custom format is selected) */}
        {responseMode !== 'auto' && (
          <div className="flex items-center justify-between px-3 py-1 mb-2 rounded-lg bg-[#F5A623]/10 border border-[#F5A623]/25 text-xs text-[#F7C05A] animate-message-in">
            <div className="flex items-center gap-2 min-w-0 truncate">
              <CurrentModeIcon size={14} className="text-[#F5A623] flex-shrink-0" />
              <span className="font-semibold text-[#FFFFFF] whitespace-nowrap">
                {currentModeConfig.label}
                {currentModeConfig.badgeCode ? ` (${currentModeConfig.badgeCode})` : ''}:
              </span>
              <span className="text-[#C8C8C8] truncate text-[11px]">
                {currentModeConfig.directiveSummary}
              </span>
            </div>
            <button
              type="button"
              onClick={() => setResponseMode('auto')}
              className="text-[10px] text-[#A8A8A8] hover:text-[#FFFFFF] ml-2 px-1.5 py-0.5 rounded hover:bg-[#333333] transition-colors flex-shrink-0 font-medium cursor-pointer"
              title="Reset response mode to Auto"
            >
              Reset to Auto ✕
            </button>
          </div>
        )}

        {/* Main Composer Input Box (Clean, Elegant, Production-Ready) */}
        <div className="flex items-center gap-3 min-h-[62px] rounded-2xl bg-[#282828] border border-[#444444] px-4 py-2.5 focus-within:border-[#F5A623] focus-within:ring-1 focus-within:ring-[#F5A623]/30 transition-all shadow-xl shadow-black/25">
          <button
            type="button"
            className="p-1 text-[#888888] hover:text-[#D4D4D4] transition-colors flex-shrink-0 cursor-pointer"
            title="Attach a document"
            aria-label="Attach a document"
            tabIndex={-1}
          >
            <Paperclip size={20} />
          </button>

          <textarea
            ref={textareaRef}
            value={content}
            onChange={(e) => setContent(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={placeholderText}
            rows={1}
            disabled={disabled || isGenerating}
            style={{ height: 24 }}
            className="flex-1 bg-transparent self-center text-[15px] text-[#FFFFFF] placeholder-[#777777] resize-none focus:outline-none max-h-40 leading-[1.5] font-sans"
          />

          <button
            onClick={handleSubmit}
            disabled={!canSend}
            className={`w-[44px] h-[44px] rounded-xl flex items-center justify-center flex-shrink-0 transition-all ${canSend
                ? 'bg-[#F5A623] hover:bg-[#F7C05A] text-[#121212] cursor-pointer shadow-md shadow-[#F5A623]/25 font-bold'
                : 'bg-[#3A3A3A] text-[#666666] cursor-not-allowed'
              }`}
            title="Send inquiry"
            aria-label="Send inquiry"
          >
            <PaperPlaneRight size={18} weight="fill" />
          </button>
        </div>
      </div>
    </div>
  );
};
