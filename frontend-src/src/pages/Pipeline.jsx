import { useState, useEffect, useRef } from "react";

const COLUMN_PAGE = 25;   // cards rendered per kanban column before "load more"
const LIST_PAGE = 50;     // rows per page in list view
import { Link, useNavigate } from "react-router-dom";
import {
  GitBranch, RefreshCw, SlidersHorizontal, LayoutGrid, List,
  Mail, CheckCircle, Clock, AlertCircle, XCircle, Award, Search, X, Users, AlertTriangle, MoreHorizontal,
  ChevronLeft, ChevronRight,
} from "lucide-react";
import { api } from "../lib/api";
import { useToast } from "../components/Toast";
import PageHeader from "../components/ui/PageHeader";
import { Skeleton, EmptyState, ErrorState } from "../components/ui/States";
import { StageBadge as UIStageBadge, StageDot } from "../components/ui/Badge";
import Button, { FOCUS_RING } from "../components/ui/Button";
import { FIELD_CLASS } from "../components/ui/Input";
import { cardClass } from "../components/ui/Card";
import FilterBar, { useFilters, applyFilters, dateRangeMatch } from "../components/FilterBar";

// Pipeline stage keys mapped onto Ledger stage colours (DESIGN_SYSTEM.md §2 Stage dots).
const STAGES = [
  { key: "applied", label: "Applied", ledger: "applied" },
  { key: "replied", label: "Replied", ledger: "screening" },
  { key: "interviewing", label: "Interviewing", ledger: "interview" },
  { key: "offer", label: "Offer", ledger: "offer" },
  { key: "rejected", label: "Rejected", ledger: "closed" },
];

function StageBadge({ stage }) {
  const s = STAGES.find((st) => st.key === stage) || STAGES[0];
  return <UIStageBadge stage={s.ledger} label={s.label} />;
}

// "Stale" = an open application (not offer/rejected) with no update for STALE_DAYS. Heuristic from updated_at.
const STALE_DAYS = 7;
const OPEN_STAGES = new Set(["applied", "replied", "interviewing"]);
function daysSince(dateStr) {
  if (!dateStr) return null;
  const t = new Date(dateStr).getTime();
  return Number.isNaN(t) ? null : Math.floor((Date.now() - t) / 86400000);
}

function timeAgo(dateStr) {
  if (!dateStr) return "";
  const d = new Date(dateStr);
  const now = new Date();
  const diff = Math.floor((now - d) / 1000);
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  const days = Math.floor(diff / 86400);
  if (days === 1) return "1d ago";
  if (days < 7) return `${days}d ago`;
  return `${Math.floor(days / 7)}w ago`;
}

function CompanyScanBtn({ company }) {
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);

  if (!company) return null;

  const handleScan = async (e) => {
    e.stopPropagation();
    setLoading(true);
    try {
      const data = await api.scanCompany(company);
      setResult(data);
    } catch {} finally {
      setLoading(false);
    }
  };

  return (
    <div className="relative">
      <button onClick={handleScan} disabled={loading}
        className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] text-fg-muted hover:text-text-primary hover:bg-surface-2 transition-colors disabled:opacity-50"
        title="Scan company health">
        {loading ? <RefreshCw size={10} className="animate-spin" /> : <Search size={10} />}
        Scan
      </button>
      {result && (
        <div className="absolute left-0 top-full mt-1 z-20 bg-bg-secondary border border-border rounded-lg shadow-xl p-3 w-56"
          onClick={e => e.stopPropagation()}>
          <p className="text-xs font-semibold text-fg-primary mb-2">{company}</p>
          {result.signals?.map((s, i) => (
            <div key={i} className="flex items-start gap-1.5 py-0.5">
              <span className={`text-[10px] ${s.positive ? 'text-success' : 'text-warning'}`}>{s.positive ? '+' : '!'}</span>
              <span className="text-[10px] text-fg-secondary">{s.text || s.signal}</span>
            </div>
          ))}
          {(!result.signals || result.signals.length === 0) && (
            <p className="text-[10px] text-fg-muted">{result.summary || 'No signals found'}</p>
          )}
          <button onClick={(e) => { e.stopPropagation(); setResult(null); }}
            className="mt-2 text-[10px] text-fg-muted hover:text-fg-primary">Close</button>
        </div>
      )}
    </div>
  );
}

function ConnectionsBtn({ company }) {
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);

  if (!company) return null;

  const handleFind = async (e) => {
    e.stopPropagation();
    setLoading(true);
    try {
      const data = await api.getConnections(company);
      setResult(data);
    } catch {} finally {
      setLoading(false);
    }
  };

  return (
    <div className="relative">
      <button onClick={handleFind} disabled={loading}
        className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] text-fg-muted hover:text-info hover:bg-info-bg transition-colors disabled:opacity-50"
        title="Find connections">
        {loading ? <RefreshCw size={10} className="animate-spin" /> : <Users size={10} />}
        Connections
      </button>
      {result && (
        <div className="absolute left-0 top-full mt-1 z-20 bg-bg-secondary border border-border rounded-lg shadow-xl p-3 w-56"
          onClick={e => e.stopPropagation()}>
          <p className="text-xs font-semibold text-fg-primary mb-2">Connections at {company}</p>
          {result.contacts?.length > 0 ? result.contacts.slice(0, 5).map((c, i) => (
            <div key={i} className="py-1 text-[10px]">
              <span className="text-fg-primary font-medium">{c.name}</span>
              {c.detail && <span className="text-fg-muted ml-1">· {c.detail}</span>}
            </div>
          )) : (
            <p className="text-[10px] text-fg-muted">{result.message || 'No connections found'}</p>
          )}
          <button onClick={(e) => { e.stopPropagation(); setResult(null); }}
            className="mt-2 text-[10px] text-fg-muted hover:text-fg-primary">Close</button>
        </div>
      )}
    </div>
  );
}

function KanbanCard({ lead, onClick, onStageChange }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef(null);

  useEffect(() => {
    if (!menuOpen) return;
    const handleClickOutside = (e) => {
      if (menuRef.current && !menuRef.current.contains(e.target)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener('click', handleClickOutside, true);
    return () => document.removeEventListener('click', handleClickOutside, true);
  }, [menuOpen]);

  const age = daysSince(lead.updated_at || lead.created_at);
  const stale = OPEN_STAGES.has(lead.stage) && age !== null && age > STALE_DAYS;
  const [dragging, setDragging] = useState(false);

  return (
    <div
      draggable
      onDragStart={(e) => { e.dataTransfer.setData("text/x-lead-id", String(lead.id)); e.dataTransfer.effectAllowed = "move"; setDragging(true); }}
      onDragEnd={() => setDragging(false)}
      className={`group relative rounded-lg bg-surface border p-3 flex flex-col gap-1.5 hover:border-text-tertiary transition-colors focus-within:border-text-tertiary cursor-grab active:cursor-grabbing ${
        "border-border"} ${dragging ? "opacity-60 shadow-md motion-safe:rotate-1" : ""}`}>
      <div className="flex items-center gap-2 min-w-0">
        <span className="text-xs text-text-secondary truncate flex-1">{lead.company || "—"}</span>
        {/* Move-to menu: keyboard-reachable alternative to drag (§6.7) */}
        <div className="relative shrink-0" ref={menuRef}>
          <button
            type="button"
            aria-label={`Move ${lead.role || "lead"} to another stage`}
            aria-haspopup="menu"
            aria-expanded={menuOpen}
            onClick={(e) => { e.stopPropagation(); setMenuOpen(!menuOpen); }}
            className={`h-6 w-6 inline-flex items-center justify-center rounded-md text-text-secondary hover:bg-surface-2 hover:text-text-primary opacity-0 group-hover:opacity-100 focus-visible:opacity-100 ${menuOpen ? "opacity-100" : ""} ${FOCUS_RING}`}
          >
            <MoreHorizontal size={14} aria-hidden="true" />
          </button>
          {menuOpen && (
            <div role="menu" className="absolute right-0 top-full mt-1 bg-surface border border-border rounded-lg shadow-md z-30 p-1 w-40"
              onClick={(e) => e.stopPropagation()}>
              {STAGES.filter((s) => s.key !== lead.stage).map((s) => (
                <button key={s.key} type="button" role="menuitem"
                  onClick={() => { onStageChange(lead.id, s.key); setMenuOpen(false); }}
                  className={`w-full flex items-center gap-2 h-8 px-2.5 rounded-md text-sm text-text-secondary hover:bg-surface-2 hover:text-text-primary ${FOCUS_RING}`}>
                  <StageDot stage={s.ledger} />
                  Move to {s.label}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
      <button type="button" onClick={() => onClick(lead)}
        className={`text-left text-sm font-medium text-text-primary line-clamp-2 rounded-sm ${FOCUS_RING} after:absolute after:inset-0 after:content-['']`}>
        {lead.role || "Unknown Role"}
      </button>
      <div className="flex items-center gap-2 text-xs text-text-tertiary min-w-0">
        {stale ? (
          <span className="inline-flex items-center gap-1 text-text-secondary">
            <AlertTriangle size={12} aria-hidden="true" className="text-warning" />
            {lead.stage === "applied" ? "No reply" : "No update"} · {age}d
          </span>
        ) : (
          <span className="truncate">{lead.recipient_name || lead.recipient_email || timeAgo(lead.updated_at || lead.created_at)}</span>
        )}
      </div>
      <div className="relative z-10 flex items-center gap-1">
        <CompanyScanBtn company={lead.company} />
        <ConnectionsBtn company={lead.company} />
        <Link to={`/studio/${lead.id}`} aria-label={`Open ${lead.role || "lead"} in Apply Studio`}
          className={`ml-auto text-xs font-medium text-text-secondary hover:text-text-primary underline underline-offset-2 rounded-sm ${FOCUS_RING}`}>
          Apply Studio
        </Link>
      </div>
    </div>
  );
}

function KanbanColumn({ stage, leads, onCardClick, onStageChange }) {
  const s = STAGES.find((st) => st.key === stage.key);
  const colLeads = leads.filter((l) => l.stage === stage.key);
  const [shown, setShown] = useState(COLUMN_PAGE);
  // Filters/search changed: start from the top again
  useEffect(() => { setShown(COLUMN_PAGE); }, [colLeads.length]);
  const visible = colLeads.slice(0, shown);
  const remaining = colLeads.length - visible.length;
  const [over, setOver] = useState(false);
  const onDragOver = (e) => {
    if (!e.dataTransfer.types.includes("text/x-lead-id")) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    if (!over) setOver(true);
  };
  const onDrop = (e) => {
    e.preventDefault();
    setOver(false);
    const id = Number(e.dataTransfer.getData("text/x-lead-id"));
    if (id) onStageChange(id, stage.key);
  };

  const onScroll = (e) => {
    const el = e.currentTarget;
    if (remaining > 0 && el.scrollTop + el.clientHeight >= el.scrollHeight - 200) {
      setShown((n) => n + COLUMN_PAGE);
    }
  };

  return (
    <section aria-label={`${stage.label}, ${colLeads.length} leads`}
      onDragOver={onDragOver} onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOver(false); }} onDrop={onDrop}
      className={`flex-1 min-w-[220px] flex flex-col overflow-hidden rounded-lg transition-colors ${over ? "bg-accent-subtle shadow-[inset_0_0_0_2px_var(--accent)]" : ""}`}>
      <div className="flex items-center gap-2 h-7 px-1 mb-2">
        <StageDot stage={s.ledger} />
        <h3 className="text-sm font-semibold text-text-primary">{stage.label}</h3>
        <span className="text-xs text-text-secondary tabular-nums">{colLeads.length}</span>
      </div>
      <div className="flex-1 min-h-0 overflow-y-auto space-y-2" onScroll={onScroll}>
        {colLeads.length === 0 ? (
          <div className="text-center py-8 text-xs text-text-tertiary">No leads</div>
        ) : (
          <>
            {visible.map((lead) => (
              <KanbanCard key={lead.id} lead={lead} onClick={onCardClick} onStageChange={onStageChange} />
            ))}
            {remaining > 0 && (
              <button
                type="button"
                onClick={() => setShown((n) => n + COLUMN_PAGE)}
                className={`w-full h-8 text-xs font-medium text-text-secondary hover:text-text-primary hover:bg-surface rounded-md border border-dashed border-border ${FOCUS_RING}`}
              >
                Show {Math.min(COLUMN_PAGE, remaining)} more · {remaining} left
              </button>
            )}
          </>
        )}
      </div>
    </section>
  );
}

function ListRow({ lead, onClick }) {
  return (
    <div
      onClick={() => onClick(lead)}
      className="flex items-center gap-3 px-4 py-3 border-b border-border last:border-0 hover:bg-bg-tertiary/50 cursor-pointer transition-colors"
    >
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2">
          <span className="text-sm font-medium text-fg-primary truncate">{lead.role || "Unknown Role"}</span>
          {lead.company && <span className="text-xs text-fg-muted">@ {lead.company}</span>}
        </div>
        <p className="text-xs text-fg-muted mt-0.5 truncate">{lead.recipient_name} &mdash; {lead.recipient_email}</p>
      </div>
      <StageBadge stage={lead.stage} />
      <div className="flex items-center gap-1 shrink-0">
        <CompanyScanBtn company={lead.company} />
        <ConnectionsBtn company={lead.company} />
      </div>
      <span className="text-xs text-fg-muted shrink-0 w-16 text-right">{timeAgo(lead.updated_at || lead.created_at)}</span>
    </div>
  );
}

export default function Pipeline() {
  const navigate = useNavigate();
  const { toast } = useToast();
  const [leads, setLeads] = useState([]);
  const [stats, setStats] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [view, setView] = useState("board"); // board | list
  const [listPage, setListPage] = useState(0);
  const [syncing, setSyncing] = useState(false);
  const [search, setSearch] = useState("");

  const pipelineFilterDefs = [
    { key: 'stage', type: 'select', label: 'Stage', options: [
      { label: 'All Stages', value: '' },
      ...STAGES.map(s => ({ label: s.label, value: s.key })),
    ], match: (item, v) => item.stage === v },
    { key: 'date_range', type: 'dateRange', match: dateRangeMatch('created_at') },
  ];
  const pipelineFilters = useFilters(pipelineFilterDefs);

  useEffect(() => {
    load();
  }, []);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const [pipeline, pStats] = await Promise.all([api.getPipeline(), api.getPipelineStats()]);
      setLeads(pipeline.leads || []);
      setStats(pStats);
    } catch (err) {
      setError(err.message);
      toast({ type: "error", title: "Failed to load pipeline", description: err.message });
    } finally {
      setLoading(false);
    }
  }

  async function handleSync() {
    setSyncing(true);
    try {
      const res = await api.syncPipeline();
      toast({ type: "success", title: "Pipeline synced", description: res.message });
      await load();
    } catch (err) {
      toast({ type: "error", title: "Sync failed", description: err.message });
    } finally {
      setSyncing(false);
    }
  }

  // Optimistic move (drag or menu) with rollback if the server rejects it.
  async function handleStageChange(leadId, newStage) {
    const before = leads.find((l) => l.id === leadId);
    if (!before || before.stage === newStage) return;
    const oldStage = before.stage;
    const bump = (from, to) => setStats((p) => ({ ...p, [from]: Math.max(0, (p[from] || 1) - 1), [to]: (p[to] || 0) + 1 }));
    setLeads((prev) => prev.map((l) => l.id === leadId ? { ...l, stage: newStage, updated_at: new Date().toISOString() } : l));
    bump(oldStage, newStage);
    try {
      await api.updatePipelineStage({ lead_id: leadId, stage: newStage });
      toast({ type: "success", title: `Moved to ${STAGES.find((s) => s.key === newStage)?.label || newStage}` });
    } catch (err) {
      setLeads((prev) => prev.map((l) => l.id === leadId ? before : l));
      bump(newStage, oldStage);
      toast({ type: "error", title: "Couldn't move application", description: err.message });
    }
  }

  function handleCardClick(lead) {
    navigate(`/pipeline/${lead.id}`);
  }

  const q = search.trim().toLowerCase();
  let filteredLeads = q
    ? leads.filter((l) => [l.recipient_name, l.recipient_email, l.role, l.company, l.location, l.stage]
        .filter(Boolean).join(" ").toLowerCase().includes(q))
    : leads;
  filteredLeads = applyFilters(filteredLeads, pipelineFilters.values, pipelineFilterDefs);
  const pageCount = Math.max(1, Math.ceil(filteredLeads.length / LIST_PAGE));
  const page = Math.min(listPage, pageCount - 1); // clamp when filters shrink the list
  const pagedLeads = filteredLeads.slice(page * LIST_PAGE, (page + 1) * LIST_PAGE);

  return (
    <div className="min-h-screen bg-bg text-text-primary">
      <div className="max-w-screen-xl mx-auto px-6 py-8">
        {/* Header */}
        <PageHeader
          className="!px-0 !pt-0 mb-6"
          title="Pipeline"
          purpose="Every job you saved or applied to, from saved to offer."
          actions={<>
            <Button icon={RefreshCw} loading={syncing} onClick={handleSync}>
              {syncing ? "Syncing…" : "Sync emails"}
            </Button>
            {/* View toggle */}
            <div className="flex rounded-md border border-border overflow-hidden">
              <button type="button" aria-pressed={view === "board"} onClick={() => setView("board")}
                className={`flex items-center gap-1.5 h-8 px-3 text-xs font-medium transition-colors ${FOCUS_RING} ${view === "board" ? "bg-accent-subtle text-text-primary" : "bg-surface text-text-secondary hover:text-text-primary"}`}>
                <LayoutGrid size={13} /> Board
              </button>
              <button type="button" aria-pressed={view === "list"} onClick={() => setView("list")}
                className={`flex items-center gap-1.5 h-8 px-3 text-xs font-medium transition-colors ${FOCUS_RING} ${view === "list" ? "bg-accent-subtle text-text-primary" : "bg-surface text-text-secondary hover:text-text-primary"}`}>
                <List size={13} /> List
              </button>
            </div>
          </>}
        />

        {/* Search */}
        <div className="relative mb-4">
          <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-fg-muted" />
          <input type="text" aria-label="Search leads" placeholder="Search leads — name, company, role, email..."
            value={search} onChange={(e) => { setSearch(e.target.value); setListPage(0); }}
            className={`h-9 pl-9 pr-9 ${FIELD_CLASS}`} />
          {search && (
            <button type="button" aria-label="Clear search" onClick={() => setSearch("")} className="absolute right-3 top-1/2 -translate-y-1/2 text-fg-muted hover:text-fg-primary">
              <X size={14} />
            </button>
          )}
        </div>

        {/* Filters */}
        <div className="mb-4">
          <FilterBar
            filters={pipelineFilterDefs}
            values={pipelineFilters.values}
            onChange={pipelineFilters.setFilter}
            onClear={pipelineFilters.clearFilters}
            isFiltered={pipelineFilters.isFiltered}
            resultCount={filteredLeads.length}
            totalCount={leads.length}
          />
        </div>

        {/* Stats: neutral numbers, the stage dot carries the colour */}
        <dl className={cardClass("grid grid-cols-5 divide-x divide-border-subtle mb-6", false)}>
          {[
            { label: "Total tracked", value: stats.total || 0 },
            { label: "Interviewing", value: stats.interviewing || 0, stage: "interview" },
            { label: "Replied", value: stats.replied || 0, stage: "screening" },
            { label: "Pending", value: stats.applied || 0, stage: "applied" },
            { label: "Rejected", value: stats.rejected || 0, stage: "closed" },
          ].map((s) => (
            <div key={s.label} className="px-5 py-4">
              <dt className="flex items-center gap-1.5 text-xs font-medium text-text-secondary">
                {s.stage && <StageDot stage={s.stage} />}{s.label}
              </dt>
              <dd className="mt-1 text-2xl font-semibold text-text-primary tabular-nums">{s.value}</dd>
            </div>
          ))}
        </dl>

        {/* Content */}
        {loading ? (
          <Skeleton rows={6} label="Loading pipeline…" />
        ) : error ? (
          <ErrorState title="Couldn't load your pipeline" description={error} onRetry={load} />
        ) : leads.length === 0 ? (
          <EmptyState
            icon={GitBranch}
            title="Your pipeline is empty"
            description="Save jobs from Discover and they'll appear here. Already applied or emailed people? Sync your sent emails to bring them in."
            action={{ label: 'Find jobs', to: '/find', icon: Search, primary: true }}
            secondaryAction={{ label: syncing ? 'Syncing…' : 'Sync sent emails', icon: RefreshCw, onClick: handleSync, disabled: syncing }}
          />
        ) : view === "board" ? (
          /* Kanban Board */
          <div className="flex gap-3 overflow-x-auto pb-4" style={{ height: "calc(100vh - 340px)", minHeight: 420 }}>
            {STAGES.map((stage) => (
              <KanbanColumn key={stage.key} stage={stage} leads={filteredLeads} onCardClick={handleCardClick} onStageChange={handleStageChange} />
            ))}
          </div>
        ) : (
          /* List View */
          <div className="bg-bg-secondary rounded-xl border border-border overflow-hidden">
            <div className="flex items-center px-4 py-2.5 bg-bg-tertiary border-b border-border text-xs font-medium text-fg-muted">
              <span className="flex-1">Role / Contact</span>
              <span className="w-24 text-center">Status</span>
              <span className="w-16 text-right">When</span>
            </div>
            <div className="max-h-[calc(100vh-420px)] overflow-y-auto">
              {pagedLeads.map((lead) => (
                <ListRow key={lead.id} lead={lead} onClick={handleCardClick} />
              ))}
            </div>
            {pageCount > 1 && (
              <div className="flex items-center justify-between px-4 py-2.5 border-t border-border text-xs text-fg-muted">
                <span>
                  {page * LIST_PAGE + 1}–{Math.min((page + 1) * LIST_PAGE, filteredLeads.length)} of {filteredLeads.length}
                </span>
                <div className="flex items-center gap-1">
                  <button onClick={() => setListPage(page - 1)} disabled={page === 0}
                    className="p-1.5 rounded-md hover:bg-bg-tertiary disabled:opacity-30" aria-label="Previous page">
                    <ChevronLeft size={14} />
                  </button>
                  <span className="px-2">Page {page + 1} / {pageCount}</span>
                  <button onClick={() => setListPage(page + 1)} disabled={page >= pageCount - 1}
                    className="p-1.5 rounded-md hover:bg-bg-tertiary disabled:opacity-30" aria-label="Next page">
                    <ChevronRight size={14} />
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
