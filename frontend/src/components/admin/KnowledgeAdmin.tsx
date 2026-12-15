import React, { useEffect, useMemo, useState } from 'react';
import {
  ArrowLeft,
  FileText,
  Trash,
  UploadSimple,
  CheckCircle,
  WarningCircle,
  Database,
  CaretDown,
  CaretUp,
  FolderSimple,
  PencilSimple,
  X,
  Funnel,
  Buildings,
  Users,
  Cpu,
  Gear,
  Briefcase,
  MagnifyingGlass,
} from '@phosphor-icons/react';
import { deleteDocument, fetchDocuments, updateDocument, uploadDocument } from '../../api/documents';
import { fetchKnowledgeDomains, getRAGStats } from '../../api/rag';
import type { DocumentItem, RAGStats } from '../../types/document';
import type { KnowledgeDomain } from '../../types/chat';
import { useAuth } from '../../context/AuthContext';

interface KnowledgeAdminProps {
  onBackToChat: () => void;
}

// High-level Section Groups requested by user: "hr", "company profile", "technical", "operations", "management"
interface SectionDefinition {
  id: string;
  label: string;
  icon: React.ComponentType<any>;
  color: string;
  badgeBg: string;
  badgeText: string;
  badgeBorder: string;
  description: string;
  domainMatches: string[]; // matches domain_slug or domain_name
}

const SECTIONS: SectionDefinition[] = [
  {
    id: 'company-profile',
    label: 'Company Profile',
    icon: Buildings,
    color: '#F5A623',
    badgeBg: 'bg-[#F5A623]/15',
    badgeText: 'text-[#F7C05A]',
    badgeBorder: 'border-[#F5A623]/30',
    description: 'Corporate overview, style guide, transmittal templates, and guiding principles',
    domainMatches: ['company-profile', 'Company Profile'],
  },
  {
    id: 'hr',
    label: 'HR (Human Resources)',
    icon: Users,
    color: '#70B875',
    badgeBg: 'bg-emerald-500/15',
    badgeText: 'text-emerald-400',
    badgeBorder: 'border-emerald-500/30',
    description: 'Employee handbook, leave policies, onboarding, and people operations',
    domainMatches: ['hr', 'HR'],
  },
  {
    id: 'technical',
    label: 'Technical & Engineering',
    icon: Cpu,
    color: '#38BDF8',
    badgeBg: 'bg-sky-500/15',
    badgeText: 'text-sky-400',
    badgeBorder: 'border-sky-500/30',
    description: 'Airport systems, ICT active networking, MEP, BMS, Acoustic, and technical submissions',
    domainMatches: [
      'airport-systems',
      'Airport Systems',
      'it',
      'IT',
      'mep',
      'MEP',
      'acoustic',
      'Acoustic',
      'lighting',
      'Lighting',
      'projects',
      'Projects',
    ],
  },
  {
    id: 'operations',
    label: 'Operations & Administration',
    icon: Gear,
    color: '#A78BFA',
    badgeBg: 'bg-purple-500/15',
    badgeText: 'text-purple-400',
    badgeBorder: 'border-purple-500/30',
    description: 'Sankalit Operating System (SOS), standard operating procedures, and document control',
    domainMatches: ['operations', 'Operations and Administration'],
  },
  {
    id: 'management',
    label: 'Management & Strategy',
    icon: Briefcase,
    color: '#FB923C',
    badgeBg: 'bg-orange-500/15',
    badgeText: 'text-orange-400',
    badgeBorder: 'border-orange-500/30',
    description: 'Strategic development master, corporate governance, and leadership directives',
    domainMatches: ['management', 'Management'],
  },
];

function getDocumentSection(doc: DocumentItem): SectionDefinition {
  const domain = (doc.domain_slug || doc.domain_name || '').toLowerCase();
  const match = SECTIONS.find((sec) =>
    sec.domainMatches.some((m) => m.toLowerCase() === domain)
  );
  if (match) return match;
  return {
    id: 'general',
    label: 'General & Reference',
    icon: FolderSimple,
    color: '#9E9E9E',
    badgeBg: 'bg-[#333333]',
    badgeText: 'text-[#C8C8C8]',
    badgeBorder: 'border-[#4D4D4D]',
    description: 'Unclassified company documentation and general reference files',
    domainMatches: [],
  };
}

function formatFriendlyTitle(doc: DocumentItem): string {
  if (doc.document_title && doc.document_title.trim() && doc.document_title !== doc.filename) {
    return doc.document_title;
  }
  let name = doc.filename.replace(/\.(pdf|docx|doc|md)$/i, '');
  name = name.replace(/^[A-Z0-9]+-[A-Z0-9]+-[A-Z0-9]+-[0-9]+_/i, '');
  name = name.replace(/_Rev([0-9]+)/gi, ' (Rev $1)');
  name = name.replace(/[-_]/g, ' ');
  return name.trim() || doc.filename;
}

function getFileFormatBadge(filename: string, file_type: string) {
  const ext = (filename.split('.').pop() || file_type || '').toLowerCase();
  if (ext === 'pdf') {
    return { label: 'PDF', bg: 'bg-rose-500/15', text: 'text-rose-400', border: 'border-rose-500/30' };
  }
  if (ext === 'docx' || ext === 'doc') {
    return { label: 'DOCX', bg: 'bg-sky-500/15', text: 'text-sky-400', border: 'border-sky-500/30' };
  }
  if (ext === 'md') {
    return { label: 'MD', bg: 'bg-purple-500/15', text: 'text-purple-400', border: 'border-purple-500/30' };
  }
  return { label: ext.toUpperCase(), bg: 'bg-[#383838]', text: 'text-[#C8C8C8]', border: 'border-[#4D4D4D]' };
}

export const KnowledgeAdmin: React.FC<KnowledgeAdminProps> = ({ onBackToChat }) => {
  const { hasPermission } = useAuth();
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [domains, setDomains] = useState<KnowledgeDomain[]>([]);
  const [stats, setStats] = useState<RAGStats | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  // Filtering states
  const [selectedSection, setSelectedSection] = useState<string>('all');
  const [selectedTechDiscipline, setSelectedTechDiscipline] = useState<string>('all');
  const [selectedFormat, setSelectedFormat] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [collapsedSections, setCollapsedSections] = useState<Record<string, boolean>>({});

  // Ingestion states
  const [isUploading, setIsUploading] = useState(false);
  const [uploadDomainId, setUploadDomainId] = useState<number | undefined>(undefined);
  const [uploadTitle, setUploadTitle] = useState<string>('');
  const [uploadStatus, setUploadStatus] = useState<{ type: 'success' | 'error'; message: string } | null>(null);

  // Edit Metadata Modal state
  const [editingDoc, setEditingDoc] = useState<DocumentItem | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [editDomainId, setEditDomainId] = useState<number | undefined>(undefined);
  const [editConfidentiality, setEditConfidentiality] = useState('INTERNAL');
  const [isSavingEdit, setIsSavingEdit] = useState(false);

  const canUpload = hasPermission('document:upload');
  const canDelete = hasPermission('document:delete');

  const loadData = async () => {
    setIsLoading(true);
    try {
      const [docs, ragStats, domainList] = await Promise.all([
        fetchDocuments().catch(() => []),
        getRAGStats().catch(() => null),
        fetchKnowledgeDomains().catch(() => []),
      ]);
      setDocuments(docs);
      setStats(ragStats);
      setDomains(domainList);
      if (domainList.length > 0 && uploadDomainId === undefined) {
        setUploadDomainId(domainList[0].id);
      }
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setIsUploading(true);
    setUploadStatus(null);
    try {
      await uploadDocument(
        file,
        'COMPANY',
        'INTERNAL',
        uploadTitle.trim() || undefined,
        uploadDomainId
      );
      setUploadStatus({
        type: 'success',
        message: `Successfully ingested and embedded "${file.name}" into local SQLite.`,
      });
      setUploadTitle('');
      loadData();
    } catch (err: any) {
      setUploadStatus({
        type: 'error',
        message: err.message || 'Document ingestion failed.',
      });
    } finally {
      setIsUploading(false);
      e.target.value = '';
    }
  };

  const handleDelete = async (docId: number, filename: string) => {
    if (!window.confirm(`Permanently remove "${filename}" and all its chunk embeddings?`)) return;
    try {
      await deleteDocument(docId);
      loadData();
    } catch (err: any) {
      alert(`Delete failed: ${err.message}`);
    }
  };

  const handleOpenEdit = (doc: DocumentItem) => {
    setEditingDoc(doc);
    setEditTitle(formatFriendlyTitle(doc));
    setEditDomainId(doc.domain_id);
    setEditConfidentiality(doc.confidentiality_level || 'INTERNAL');
  };

  const handleSaveEdit = async () => {
    if (!editingDoc) return;
    setIsSavingEdit(true);
    try {
      await updateDocument(editingDoc.id, {
        document_title: editTitle.trim(),
        domain_id: editDomainId,
        confidentiality_level: editConfidentiality,
      });
      setEditingDoc(null);
      await loadData();
    } catch (err: any) {
      alert(`Update failed: ${err.message}`);
    } finally {
      setIsSavingEdit(false);
    }
  };

  const toggleSectionCollapse = (sectionId: string) => {
    setCollapsedSections((prev) => ({
      ...prev,
      [sectionId]: !prev[sectionId],
    }));
  };

  // Compute counts per section
  const sectionCounts = useMemo(() => {
    const counts: Record<string, number> = { all: documents.length };
    SECTIONS.forEach((sec) => {
      counts[sec.id] = documents.filter((d) => getDocumentSection(d).id === sec.id).length;
    });
    return counts;
  }, [documents]);

  // Compute technical sub-disciplines
  const technicalDocuments = useMemo(() => {
    return documents.filter((d) => getDocumentSection(d).id === 'technical');
  }, [documents]);

  const techDisciplines = useMemo(() => {
    const set = new Set<string>();
    technicalDocuments.forEach((d) => {
      if (d.domain_name) set.add(d.domain_name);
    });
    return Array.from(set).sort();
  }, [technicalDocuments]);

  // Filtered documents
  const filteredDocuments = useMemo(() => {
    return documents.filter((doc) => {
      const sec = getDocumentSection(doc);

      // Section Filter
      if (selectedSection !== 'all' && sec.id !== selectedSection) {
        return false;
      }

      // Technical discipline filter (when in technical section)
      if (selectedSection === 'technical' && selectedTechDiscipline !== 'all') {
        if (doc.domain_name !== selectedTechDiscipline) {
          return false;
        }
      }

      // Format Filter
      if (selectedFormat !== 'all') {
        const ext = (doc.filename.split('.').pop() || '').toLowerCase();
        if (selectedFormat === 'pdf' && ext !== 'pdf') return false;
        if (selectedFormat === 'docx' && ext !== 'docx' && ext !== 'doc') return false;
        if (selectedFormat === 'md' && ext !== 'md') return false;
      }

      // Search Query Filter
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase().trim();
        const friendlyTitle = formatFriendlyTitle(doc).toLowerCase();
        const filename = doc.filename.toLowerCase();
        const domain = (doc.domain_name || '').toLowerCase();
        const category = (doc.category_name || '').toLowerCase();
        return (
          friendlyTitle.includes(q) ||
          filename.includes(q) ||
          domain.includes(q) ||
          category.includes(q)
        );
      }

      return true;
    });
  }, [documents, selectedSection, selectedTechDiscipline, selectedFormat, searchQuery]);

  // Group filtered documents by section
  const groupedDocuments = useMemo(() => {
    const groups: Array<{ section: SectionDefinition; docs: DocumentItem[] }> = [];

    SECTIONS.forEach((sec) => {
      const docsInSec = filteredDocuments.filter((d) => getDocumentSection(d).id === sec.id);
      if (docsInSec.length > 0) {
        groups.push({ section: sec, docs: docsInSec });
      }
    });

    const otherDocs = filteredDocuments.filter(
      (d) => getDocumentSection(d).id === 'general'
    );
    if (otherDocs.length > 0) {
      groups.push({
        section: {
          id: 'general',
          label: 'General & Reference',
          icon: FolderSimple,
          color: '#9E9E9E',
          badgeBg: 'bg-[#333333]',
          badgeText: 'text-[#C8C8C8]',
          badgeBorder: 'border-[#4D4D4D]',
          description: 'Unclassified documentation and references',
          domainMatches: [],
        },
        docs: otherDocs,
      });
    }

    return groups;
  }, [filteredDocuments]);

  return (
    <div className="flex-1 overflow-y-auto p-4 sm:p-6 max-w-6xl w-full mx-auto animate-message-in">
      {/* Top Header */}
      <div className="flex items-center justify-between pb-4 mb-6 border-b border-[#383838]">
        <div className="flex items-center gap-3">
          <button
            onClick={onBackToChat}
            className="p-2 rounded-lg text-[#9E9E9E] hover:text-[#FFFFFF] hover:bg-[#333333] transition-colors"
            title="Return to Chat"
          >
            <ArrowLeft size={18} />
          </button>
          <div>
            <h1 className="text-xl font-bold text-[#FFFFFF] flex items-center gap-2">
              <span>Knowledge Base & Document Repository</span>
            </h1>
            <p className="text-xs text-[#C8C8C8] mt-0.5">
              Filtered engineering documentation organized into clear operational sections (HR, Company Profile, Technical Systems, Operations, Management)
            </p>
          </div>
        </div>

        <button
          onClick={loadData}
          className="btn-charcoal text-xs px-3.5 py-1.5 flex items-center gap-1.5"
          disabled={isLoading}
        >
          <span>Refresh</span>
        </button>
      </div>

      {/* RAG Platform Statistics Banner */}
      {stats && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-6">
          <div className="p-3.5 rounded-xl bg-[#222222] border border-[#383838]">
            <div className="text-[10px] uppercase font-bold text-[#888888] mb-1 tracking-wider">
              Total Documents
            </div>
            <div className="text-xl font-bold text-[#FFFFFF]">{stats.total_indexed_documents}</div>
          </div>
          <div className="p-3.5 rounded-xl bg-[#222222] border border-[#383838]">
            <div className="text-[10px] uppercase font-bold text-[#888888] mb-1 tracking-wider">
              Stored Vector Chunks
            </div>
            <div className="text-xl font-bold text-[#F5A623]">{stats.total_stored_chunks}</div>
          </div>
          <div className="p-3.5 rounded-xl bg-[#222222] border border-[#383838]">
            <div className="text-[10px] uppercase font-bold text-[#888888] mb-1 tracking-wider">
              Active Sections
            </div>
            <div className="text-xl font-bold text-[#FFFFFF]">{SECTIONS.length} Sections</div>
          </div>
          <div className="p-3.5 rounded-xl bg-[#222222] border border-[#383838]">
            <div className="text-[10px] uppercase font-bold text-[#888888] mb-1 tracking-wider">
              Embedding Dimensions
            </div>
            <div className="text-sm font-semibold text-[#D4D4D4] truncate font-technical mt-1">
              {stats.embedding_dimensions}d • {stats.embedding_model}
            </div>
          </div>
        </div>
      )}

      {/* Ingest Document Box (with Section Assignment) */}
      {canUpload && (
        <div className="mb-6 p-5 rounded-xl bg-[#222222] border border-[#383838]">
          <h2 className="text-sm font-bold text-[#FFFFFF] mb-1 flex items-center gap-2">
            <UploadSimple size={18} className="text-[#F5A623]" weight="bold" />
            Ingest New Document into Section
          </h2>
          <p className="text-xs text-[#A8A8A8] mb-3">
            Upload PDF or DOCX files. Select the target section so it gets properly organized and indexed.
          </p>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-3">
            <div>
              <label className="block text-[11px] font-semibold text-[#888888] uppercase mb-1">
                Target Section / Domain
              </label>
              <select
                value={uploadDomainId || ''}
                onChange={(e) => setUploadDomainId(Number(e.target.value))}
                className="w-full bg-[#1E1E1E] border border-[#3D3D3D] rounded-lg px-3 py-1.5 text-xs text-[#FFFFFF] focus:border-[#F5A623] focus:outline-none"
              >
                {domains.map((dom) => (
                  <option key={dom.id} value={dom.id}>
                    {dom.name} ({dom.description || 'Domain'})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-[11px] font-semibold text-[#888888] uppercase mb-1">
                Custom Document Title (Optional)
              </label>
              <input
                type="text"
                placeholder="e.g. Employee Travel Policy Rev 02"
                value={uploadTitle}
                onChange={(e) => setUploadTitle(e.target.value)}
                className="w-full bg-[#1E1E1E] border border-[#3D3D3D] rounded-lg px-3 py-1.5 text-xs text-[#FFFFFF] placeholder-[#666666] focus:border-[#F5A623] focus:outline-none"
              />
            </div>
          </div>

          <label className="flex flex-col items-center justify-center p-5 border-2 border-dashed border-[#3D3D3D] hover:border-[#F5A623] rounded-xl cursor-pointer bg-[#1A1A1A] transition-colors">
            <Database size={24} className="text-[#888888] mb-1.5" />
            <span className="text-xs font-medium text-[#FFFFFF]">
              {isUploading ? 'Extracting, chunking and embedding...' : 'Click to select document'}
            </span>
            <span className="text-[11px] text-[#888888] mt-0.5 font-technical">PDF or DOCX up to 50 MB</span>
            <input
              type="file"
              accept=".pdf,.docx,.doc"
              disabled={isUploading}
              onChange={handleFileUpload}
              className="hidden"
            />
          </label>

          {uploadStatus && (
            <div
              className={`mt-3 p-3 rounded-lg text-xs flex items-center gap-2 ${
                uploadStatus.type === 'success'
                  ? 'bg-[#70B875]/15 border border-[#70B875]/40 text-[#70B875]'
                  : 'bg-[#E56857]/15 border border-[#E56857]/40 text-[#E56857]'
              }`}
            >
              {uploadStatus.type === 'success' ? (
                <CheckCircle size={16} weight="bold" />
              ) : (
                <WarningCircle size={16} weight="bold" />
              )}
              <span>{uploadStatus.message}</span>
            </div>
          )}
        </div>
      )}

      {/* Filter and Search Control Bar */}
      <div className="mb-6 space-y-3">
        {/* Row 1: Section Filter Tabs */}
        <div className="flex items-center gap-1.5 overflow-x-auto pb-1 scrollbar-none select-none">
          <span className="text-[11px] font-bold text-[#888888] uppercase tracking-wider mr-1 flex items-center gap-1 flex-shrink-0">
            <Funnel size={13} className="text-[#F5A623]" />
            Section:
          </span>

          <button
            type="button"
            onClick={() => setSelectedSection('all')}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-all cursor-pointer border flex-shrink-0 flex items-center gap-1.5 ${
              selectedSection === 'all'
                ? 'bg-[#F5A623] border-[#F5A623] text-[#FFFFFF] shadow-sm font-semibold'
                : 'bg-[#222222] border-[#383838] text-[#A8A8A8] hover:text-[#FFFFFF] hover:border-[#555555]'
            }`}
          >
            <span>All Sections</span>
            <span className={`text-[10px] px-1.5 py-0.2 rounded-full ${selectedSection === 'all' ? 'bg-black/30 text-[#FFFFFF]' : 'bg-[#333333] text-[#888888]'}`}>
              {sectionCounts.all || 0}
            </span>
          </button>

          {SECTIONS.map((sec) => {
            const Icon = sec.icon;
            const count = sectionCounts[sec.id] || 0;
            const isActive = selectedSection === sec.id;
            return (
              <button
                key={sec.id}
                type="button"
                onClick={() => {
                  setSelectedSection(isActive ? 'all' : sec.id);
                  setSelectedTechDiscipline('all');
                }}
                className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-all cursor-pointer border flex-shrink-0 flex items-center gap-1.5 whitespace-nowrap ${
                  isActive
                    ? 'bg-[#2A2A2A] border-[#F5A623] text-[#FFFFFF] shadow-sm font-semibold ring-1 ring-[#F5A623]'
                    : 'bg-[#222222] border-[#383838] text-[#A8A8A8] hover:text-[#FFFFFF] hover:border-[#555555]'
                }`}
                title={sec.description}
              >
                <Icon size={14} style={{ color: sec.color }} weight={isActive ? 'bold' : 'regular'} />
                <span>{sec.label}</span>
                <span
                  className={`text-[10px] px-1.5 py-0.2 rounded-full ${
                    isActive ? 'bg-[#F5A623] text-[#FFFFFF] font-bold' : 'bg-[#333333] text-[#888888]'
                  }`}
                >
                  {count}
                </span>
              </button>
            );
          })}
        </div>

        {/* Sub-row: If Technical section selected, allow sub-filtering by technical domain */}
        {selectedSection === 'technical' && techDisciplines.length > 0 && (
          <div className="flex items-center gap-1.5 pl-2 overflow-x-auto pb-1 scrollbar-none animate-message-in">
            <span className="text-[10.5px] font-semibold text-[#38BDF8] uppercase tracking-wider mr-1">
              Discipline:
            </span>
            <button
              onClick={() => setSelectedTechDiscipline('all')}
              className={`px-2 py-0.5 rounded text-[11px] font-medium border ${
                selectedTechDiscipline === 'all'
                  ? 'bg-sky-500/20 border-sky-400 text-sky-300 font-semibold'
                  : 'bg-[#1E1E1E] border-[#333333] text-[#888888] hover:text-[#D4D4D4]'
              }`}
            >
              All Disciplines ({technicalDocuments.length})
            </button>
            {techDisciplines.map((disc) => {
              const count = technicalDocuments.filter((d) => d.domain_name === disc).length;
              const isActive = selectedTechDiscipline === disc;
              return (
                <button
                  key={disc}
                  onClick={() => setSelectedTechDiscipline(isActive ? 'all' : disc)}
                  className={`px-2 py-0.5 rounded text-[11px] font-medium border ${
                    isActive
                      ? 'bg-sky-500/20 border-sky-400 text-sky-300 font-semibold'
                      : 'bg-[#1E1E1E] border-[#333333] text-[#888888] hover:text-[#D4D4D4]'
                  }`}
                >
                  <span>{disc}</span>
                  <span className="ml-1 opacity-75">({count})</span>
                </button>
              );
            })}
          </div>
        )}

        {/* Row 2: Search Input & Format Filter */}
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3 bg-[#202020] p-2.5 rounded-xl border border-[#333333]">
          {/* Search Bar */}
          <div className="relative flex-1">
            <MagnifyingGlass size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#888888]" />
            <input
              type="text"
              placeholder="Search documents by readable name, code, category, or section..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full bg-[#181818] border border-[#383838] rounded-lg pl-9 pr-8 py-1.5 text-xs text-[#FFFFFF] placeholder-[#777777] focus:border-[#F5A623] focus:outline-none"
            />
            {searchQuery && (
              <button
                onClick={() => setSearchQuery('')}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#888888] hover:text-[#FFFFFF]"
              >
                <X size={14} />
              </button>
            )}
          </div>

          {/* Format Selector Pills */}
          <div className="flex items-center gap-1.5 flex-shrink-0">
            <span className="text-[10px] font-bold text-[#888888] uppercase mr-1">Type:</span>
            {['all', 'pdf', 'docx', 'md'].map((fmt) => (
              <button
                key={fmt}
                type="button"
                onClick={() => setSelectedFormat(fmt)}
                className={`px-2 py-1 rounded text-[11px] font-medium border uppercase ${
                  selectedFormat === fmt
                    ? 'bg-[#383838] border-[#F5A623] text-[#F7C05A] font-bold'
                    : 'bg-[#181818] border-[#333333] text-[#888888] hover:text-[#D4D4D4]'
                }`}
              >
                {fmt === 'all' ? 'All Types' : fmt}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Document Sections Display */}
      {isLoading ? (
        <div className="p-12 text-center text-xs text-[#888888] bg-[#222222] rounded-xl border border-[#383838]">
          Loading indexed company documents and taxonomies...
        </div>
      ) : groupedDocuments.length === 0 ? (
        <div className="p-12 text-center text-xs text-[#888888] bg-[#222222] rounded-xl border border-[#383838]">
          No documents match the selected section &apos;{selectedSection}&apos; or search query &apos;{searchQuery}&apos;.
        </div>
      ) : (
        <div className="space-y-6">
          {groupedDocuments.map(({ section, docs }) => {
            const SectionIcon = section.icon;
            const isCollapsed = Boolean(collapsedSections[section.id]);

            return (
              <div
                key={section.id}
                className="rounded-xl bg-[#222222] border border-[#383838] overflow-hidden shadow-sm"
              >
                {/* Section Header */}
                <div
                  onClick={() => toggleSectionCollapse(section.id)}
                  className="px-5 py-3.5 bg-[#252525] border-b border-[#383838] flex items-center justify-between cursor-pointer hover:bg-[#2A2A2A] transition-colors select-none"
                >
                  <div className="flex items-center gap-3">
                    <div
                      className="w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0"
                      style={{ backgroundColor: `${section.color}20`, color: section.color }}
                    >
                      <SectionIcon size={18} weight="bold" />
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <h3 className="text-sm font-bold text-[#FFFFFF] tracking-wide">
                          {section.label}
                        </h3>
                        <span
                          className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${section.badgeBg} ${section.badgeText} ${section.badgeBorder}`}
                        >
                          {docs.length} {docs.length === 1 ? 'document' : 'documents'}
                        </span>
                      </div>
                      <p className="text-[11px] text-[#A8A8A8] mt-0.5">{section.description}</p>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 text-[#888888]">
                    {isCollapsed ? <CaretDown size={16} /> : <CaretUp size={16} />}
                  </div>
                </div>

                {/* Section Document Cards */}
                {!isCollapsed && (
                  <div className="divide-y divide-[#333333]">
                    {docs.map((doc) => {
                      const friendlyTitle = formatFriendlyTitle(doc);
                      const fmt = getFileFormatBadge(doc.filename, doc.file_type);

                      return (
                        <div
                          key={doc.id}
                          className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 hover:bg-[#282828] transition-colors"
                        >
                          {/* Left: Icon, Friendly Name, Filename & Badges */}
                          <div className="flex items-start gap-3.5 min-w-0 pr-2">
                            {/* Format Badge Icon */}
                            <div
                              className={`w-9 h-9 rounded-lg flex flex-col items-center justify-center flex-shrink-0 mt-0.5 border ${fmt.bg} ${fmt.border}`}
                              title={doc.filename}
                            >
                              <FileText size={16} className={fmt.text} weight="bold" />
                              <span className={`text-[9px] font-bold uppercase leading-none mt-0.5 ${fmt.text}`}>
                                {fmt.label}
                              </span>
                            </div>

                            {/* Titles and Taxonomic Badges */}
                            <div className="min-w-0">
                              {/* Primary Headline: Friendly Document Name */}
                              <div className="text-sm font-semibold text-[#FFFFFF] leading-snug">
                                {friendlyTitle}
                              </div>

                              {/* Secondary Subtitle: Technical Filename Code */}
                              <div className="text-xs text-[#9E9E9E] mt-1 flex flex-wrap items-center gap-2">
                                <span className="font-technical text-[11px] text-[#D4D4D4] bg-[#1C1C1C] px-1.5 py-0.5 rounded border border-[#333333]">
                                  {doc.filename}
                                </span>

                                {/* Section Tag */}
                                <span
                                  className={`px-2 py-0.5 rounded text-[10.5px] font-medium border ${section.badgeBg} ${section.badgeText} ${section.badgeBorder}`}
                                >
                                  {doc.domain_name || section.label}
                                </span>

                                {/* Category Tag */}
                                {doc.category_name && (
                                  <span className="px-2 py-0.5 rounded bg-[#2A2A2A] text-[#C8C8C8] text-[10.5px] font-technical border border-[#3D3D3D]">
                                    {doc.category_name}
                                  </span>
                                )}

                                <span>•</span>
                                <span className="text-[#A8A8A8] font-technical text-[11px]">
                                  {(doc.chunk_count || doc.total_chunks || 0)} chunks
                                </span>
                                <span>•</span>
                                <span className="text-[#A8A8A8] font-technical text-[11px]">
                                  {doc.character_count.toLocaleString()} chars
                                </span>
                              </div>
                            </div>
                          </div>

                          {/* Right: Metadata Status & Actions */}
                          <div className="flex items-center gap-2.5 self-end sm:self-center flex-shrink-0">
                            <span className="px-2 py-0.5 rounded bg-[#1F1F1F] text-[#888888] text-[10px] uppercase font-technical border border-[#333333]">
                              {doc.confidentiality_level || 'INTERNAL'}
                            </span>

                            <span className="text-[11px] text-[#777777] font-technical hidden md:inline">
                              {new Date(doc.created_at).toLocaleDateString()}
                            </span>

                            {/* Edit Metadata Button */}
                            {canUpload && (
                              <button
                                onClick={() => handleOpenEdit(doc)}
                                className="p-1.5 rounded-lg text-[#888888] hover:text-[#F5A623] hover:bg-[#333333] transition-colors"
                                title="Edit Document Title or Section"
                              >
                                <PencilSimple size={15} />
                              </button>
                            )}

                            {/* Delete Document Button */}
                            {canDelete && (
                              <button
                                onClick={() => handleDelete(doc.id, doc.filename)}
                                className="p-1.5 rounded-lg text-[#888888] hover:text-[#E56857] hover:bg-[#333333] transition-colors"
                                title="Permanently delete document"
                              >
                                <Trash size={15} />
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Edit Metadata Modal */}
      {editingDoc && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm animate-message-in">
          <div className="bg-[#222222] border border-[#383838] rounded-xl max-w-lg w-full p-6 shadow-2xl">
            <div className="flex items-center justify-between pb-3 mb-4 border-b border-[#383838]">
              <h3 className="text-base font-bold text-[#FFFFFF] flex items-center gap-2">
                <PencilSimple size={18} className="text-[#F5A623]" />
                Edit Document Information
              </h3>
              <button
                onClick={() => setEditingDoc(null)}
                className="text-[#888888] hover:text-[#FFFFFF]"
              >
                <X size={18} />
              </button>
            </div>

            <div className="space-y-4 text-xs">
              <div>
                <label className="block text-[11px] font-semibold text-[#888888] uppercase mb-1">
                  Original Filename
                </label>
                <div className="font-technical text-xs text-[#A8A8A8] bg-[#181818] p-2 rounded border border-[#333333]">
                  {editingDoc.filename}
                </div>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#FFFFFF] uppercase mb-1">
                  Display Document Title
                </label>
                <input
                  type="text"
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  placeholder="Enter human-readable name..."
                  className="w-full bg-[#181818] border border-[#3D3D3D] rounded-lg p-2.5 text-xs text-[#FFFFFF] focus:border-[#F5A623] focus:outline-none"
                />
                <span className="text-[10.5px] text-[#888888] mt-1 block">
                  This clean name will be prominently displayed across the dashboard and knowledge base.
                </span>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#FFFFFF] uppercase mb-1">
                  Assigned Section / Domain
                </label>
                <select
                  value={editDomainId || ''}
                  onChange={(e) => setEditDomainId(Number(e.target.value))}
                  className="w-full bg-[#181818] border border-[#3D3D3D] rounded-lg p-2.5 text-xs text-[#FFFFFF] focus:border-[#F5A623] focus:outline-none"
                >
                  {domains.map((dom) => (
                    <option key={dom.id} value={dom.id}>
                      {dom.name} ({dom.description || 'Domain'})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-[#FFFFFF] uppercase mb-1">
                  Confidentiality Level
                </label>
                <select
                  value={editConfidentiality}
                  onChange={(e) => setEditConfidentiality(e.target.value)}
                  className="w-full bg-[#181818] border border-[#3D3D3D] rounded-lg p-2.5 text-xs text-[#FFFFFF] focus:border-[#F5A623] focus:outline-none"
                >
                  <option value="PUBLIC">PUBLIC</option>
                  <option value="INTERNAL">INTERNAL</option>
                  <option value="CONFIDENTIAL">CONFIDENTIAL</option>
                  <option value="RESTRICTED">RESTRICTED</option>
                </select>
              </div>
            </div>

            <div className="flex items-center justify-end gap-2.5 mt-6 pt-4 border-t border-[#383838]">
              <button
                type="button"
                onClick={() => setEditingDoc(null)}
                className="px-4 py-2 rounded-lg text-xs font-medium text-[#A8A8A8] hover:bg-[#333333] hover:text-[#FFFFFF] transition-colors"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleSaveEdit}
                disabled={isSavingEdit || !editTitle.trim()}
                className="btn-primary text-xs px-5 py-2 font-semibold"
              >
                {isSavingEdit ? 'Saving...' : 'Save Changes'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
