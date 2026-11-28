import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Search, MapPin, Briefcase, X } from "lucide-react";
import { api } from "../lib/api";
import { useToast } from "../components/Toast";
import Button, { FOCUS_RING } from "../components/ui/Button";
import Badge from "../components/ui/Badge";
import { cardClass } from "../components/ui/Card";
import { EmptyState, ErrorState, Skeleton } from "../components/ui/States";
import { FIELD_CLASS } from "../components/ui/Input";
import { SEARCHED_KEY } from "../lib/journey";
import JobPreview, { useWhyMatch, fitTone, postedLabel } from "../components/discover/JobPreview";

// Discover › Search (design frame 02): results list + preview split.
const PLATFORMS = ["LinkedIn", "Naukri", "Wellfound"];
const POSTED = [["", "Any time"], ["1", "24 hours"], ["7", "7 days"], ["30", "30 days"]];
const MIN_FIT = [["", "Any fit"], ["50", "50%+"], ["70", "70%+"], ["85", "85%+"]];
const REMOTE_RE = /remote|work from home|anywhere/i;

function Pill({ on, onClick, children, ...rest }) {
  return (
    <button type="button" aria-pressed={on} onClick={onClick} {...rest}
      className={`inline-flex items-center h-6 px-2 rounded-md text-xs font-medium ${FOCUS_RING} ${
        on ? "bg-accent-subtle text-text-primary" : "bg-surface-2 text-text-secondary hover:text-text-primary"}`}>
      {children}
    </button>
  );
}

function PillSelect({ label, value, options, onChange }) {
  return (
    <label className="inline-flex items-center gap-1 h-6 pl-2 pr-1 rounded-md bg-surface-2 text-xs font-medium text-text-secondary">
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)}
        className={`bg-transparent text-text-primary rounded-sm ${FOCUS_RING}`}>
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </label>
  );
}

export default function JobSearch() {
  const { toast } = useToast();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const autoRan = useRef(false);
  const listRef = useRef(null);

  const [keywords, setKeywords] = useState("");
  const [location, setLocation] = useState("");
  const [platforms, setPlatforms] = useState(new Set(PLATFORMS));
  const [jobs, setJobs] = useState([]);
  const [loading, setLoading] = useState(false);
  const [searched, setSearched] = useState(false);
  const [error, setError] = useState(null);
  const [prefillNote, setPrefillNote] = useState("");
  const [selectedUrl, setSelectedUrl] = useState(null);
  const [saved, setSaved] = useState(() => new Set());
  const [busy, setBusy] = useState(null);

  // Filters live in the URL so they survive reloads.
  const remote = params.get("remote") === "1";
  const within = params.get("within") || "";
  const minFit = params.get("fit") || "";
  const setFilter = (k, v) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v); else next.delete(k);
    setParams(next, { replace: true });
  };

  const why = useWhyMatch(jobs);

  useEffect(() => {
    let cancelled = false;
    const q = params.get("q") || "";
    const loc = params.get("loc") || "";
    (async () => {
      let kw = q, where = loc;
      if (!kw && !where) {
        try {
          const r = await api.getCareerProfile();
          kw = r.profile?.target_roles?.[0] || "";
          where = r.profile?.locations?.[0] || "";
          if (kw && !cancelled) setPrefillNote("Filled in from your job preferences.");
        } catch { /* no profile yet */ }
      }
      if (cancelled) return;
      if (kw) setKeywords(kw);
      if (where) setLocation(where);
      if (params.get("auto") === "1" && kw && !autoRan.current) {
        autoRan.current = true;
        runSearch(kw, where);
      }
    })();
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.get("q"), params.get("loc"), params.get("auto")]);

  async function runSearch(kw, where) {
    setLoading(true); setSearched(true); setError(null); setJobs([]); setSelectedUrl(null);
    try {
      const r = await api.searchJobs({ keywords: kw.trim(), location: where.trim(), platforms: [...platforms], max_jobs: 25 });
      setJobs(r.jobs || []);
      localStorage.setItem(SEARCHED_KEY, "true");
    } catch (e) {
      setError(e?.message || "Search failed. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  const visible = useMemo(() => jobs.filter((j) => {
    if (!platforms.has(j.platform)) return false;
    if (remote && !REMOTE_RE.test(`${j.location} ${j.title}`)) return false;
    if (within && j.posted) {
      const age = (Date.now() - new Date(j.posted).getTime()) / 86400000;
      if (age > Number(within)) return false;
    } else if (within && !j.is_search_link) return false;
    if (minFit && !j.is_search_link) {
      const f = why[j.url]?.fit;
      if (f == null || f < Number(minFit)) return false;
    }
    return true;
  }), [jobs, platforms, remote, within, minFit, why]);

  const selected = visible.find((j) => j.url === selectedUrl) || visible[0] || null;
  const selIndex = selected ? visible.indexOf(selected) : -1;
  const anyFilter = remote || within || minFit;

  const onListKey = (e) => {
    const dir = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (!dir || !visible.length) return;
    e.preventDefault();
    const next = visible[Math.max(0, Math.min(visible.length - 1, selIndex + dir))];
    setSelectedUrl(next.url);
    listRef.current?.querySelector(`[data-url="${CSS.escape(next.url)}"]`)?.scrollIntoView({ block: "nearest" });
  };

  async function save(job) {
    setBusy("save");
    try {
      const r = await api.saveJob(job);
      setSaved((s) => new Set(s).add(job.url));
      toast({ type: "success", title: r?.status === "duplicate" ? "Already in your pipeline" : "Saved to pipeline", description: `${job.title} at ${job.company || "Unknown"}` });
    } catch (e) {
      toast({ type: "error", title: "Could not save job", description: e?.message });
    } finally { setBusy(null); }
  }

  async function prepare(job) {
    setBusy("prepare");
    try {
      const r = await api.prepareApplication(job);
      navigate(`/studio/${r.lead_id}`);
    } catch (e) {
      toast({ type: "error", title: "Couldn't start the application", description: e?.message });
      setBusy(null);
    }
  }

  async function hide(job) {
    setJobs((js) => js.filter((j) => j.url !== job.url));
    try {
      await api.markSkipped({ url: job.url, title: job.title, company: job.company || "", location: job.location || "", platform: job.platform || "" });
      toast({ type: "info", title: "Job hidden", description: job.title });
    } catch (e) {
      setJobs((js) => [...js, job]);
      toast({ type: "error", title: "Couldn't hide job", description: e?.message });
    }
  }

  return (
    <div className="px-8 py-6 flex flex-col gap-4">
      <form onSubmit={(e) => { e.preventDefault(); if (keywords.trim()) runSearch(keywords, location); }}
        className="flex flex-wrap items-end gap-3" role="search">
        <label className="flex-1 min-w-[240px] flex flex-col gap-1.5">
          <span className="text-[13px] font-medium text-text-secondary">Job title or keywords</span>
          <span className="relative">
            <Search size={16} aria-hidden="true" className="absolute left-3 top-1/2 -translate-y-1/2 text-text-tertiary" />
            <input value={keywords} onChange={(e) => setKeywords(e.target.value)} className={`h-9 pl-9 ${FIELD_CLASS}`} />
          </span>
        </label>
        <label className="w-56 flex flex-col gap-1.5">
          <span className="text-[13px] font-medium text-text-secondary">Location</span>
          <span className="relative">
            <MapPin size={16} aria-hidden="true" className="absolute left-3 top-1/2 -translate-y-1/2 text-text-tertiary" />
            <input value={location} onChange={(e) => setLocation(e.target.value)} className={`h-9 pl-9 ${FIELD_CLASS}`} />
          </span>
        </label>
        <Button type="submit" size="lg" icon={Search} loading={loading} disabled={!keywords.trim()}>Search</Button>
      </form>

      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Filters">
        {PLATFORMS.map((p) => (
          <Pill key={p} on={platforms.has(p)} onClick={() => setPlatforms((s) => {
            const n = new Set(s); if (n.has(p)) { if (n.size > 1) n.delete(p); } else n.add(p); return n;
          })}>{p}</Pill>
        ))}
        <span className="w-px h-4 bg-border mx-1" aria-hidden="true" />
        <Pill on={remote} onClick={() => setFilter("remote", remote ? "" : "1")}>Remote</Pill>
        <PillSelect label="Posted" value={within} options={POSTED} onChange={(v) => setFilter("within", v)} />
        <PillSelect label="Fit" value={minFit} options={MIN_FIT} onChange={(v) => setFilter("fit", v)} />
        {anyFilter && (
          <Button size="sm" variant="ghost" icon={X} onClick={() => {
            const n = new URLSearchParams(params); ["remote", "within", "fit"].forEach((k) => n.delete(k)); setParams(n, { replace: true });
          }}>Clear filters</Button>
        )}
        <span className="ml-auto text-[13px] text-text-secondary">
          {prefillNote && !searched ? prefillNote : searched && !loading && !error ? <><span className="tabular-nums">{visible.length}</span> results</> : null}
        </span>
      </div>

      <div className={cardClass("grid grid-cols-1 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] overflow-hidden min-h-[480px]", false)}>
        <div className="border-b lg:border-b-0 lg:border-r border-border-subtle" aria-busy={loading || undefined}>
          {loading ? <div className="p-4"><Skeleton rows={7} height={52} label="Searching for jobs…" /></div>
            : error ? <ErrorState title="Couldn't search for jobs" description={error} onRetry={() => runSearch(keywords, location)} />
            : !searched ? <EmptyState icon={Search} title="Search for jobs" description="Type a job title and a place, then press Search. Each result shows why it fits your profile." />
            : visible.length === 0 ? (
              anyFilter && jobs.length
                ? <EmptyState icon={Briefcase} title="No matches for these filters" description="Loosen a filter to see more results."
                    action={{ label: "Clear filters", onClick: () => { const n = new URLSearchParams(params); ["remote", "within", "fit"].forEach((k) => n.delete(k)); setParams(n, { replace: true }); } }} />
                : <EmptyState icon={Briefcase} title="No jobs found" description="Try a broader job title, a different location, or turn on more platforms." />
            ) : (
              <ul ref={listRef} role="listbox" aria-label="Search results" tabIndex={0} onKeyDown={onListKey}
                aria-activedescendant={selected ? `job-${selIndex}` : undefined}
                className={`max-h-[640px] overflow-y-auto divide-y divide-border-subtle focus-visible:outline-2 focus-visible:outline-solid focus-visible:outline-[var(--focus-outline)] focus-visible:-outline-offset-2`}>
                {visible.map((j, i) => {
                  const on = j === selected;
                  const f = why[j.url]?.fit;
                  return (
                    <li key={j.url || i} id={`job-${i}`} data-url={j.url} role="option" aria-selected={on}
                      onClick={() => setSelectedUrl(j.url)}
                      className={`px-4 py-2.5 cursor-pointer ${on ? "bg-accent-subtle shadow-[inset_2px_0_0_var(--accent)]" : "hover:bg-surface-2"}`}>
                      <div className="flex items-center gap-2">
                        <span className="flex-1 min-w-0 text-sm font-medium text-text-primary truncate">{j.title}</span>
                        {f != null && <Badge tone={fitTone(f)}>{f}%</Badge>}
                      </div>
                      <p className="text-xs text-text-secondary truncate">
                        {[j.company, j.location, postedLabel(j.posted)].filter(Boolean).join(" · ")}
                      </p>
                    </li>
                  );
                })}
              </ul>
            )}
        </div>
        <div className="min-w-0" aria-live="polite">
          {!loading && !error && searched && (
            <JobPreview job={selected} why={selected ? why[selected.url] : null} saved={selected && saved.has(selected.url)} busy={busy}
              onSave={() => save(selected)} onPrepare={() => prepare(selected)} onHide={() => hide(selected)} />
          )}
        </div>
      </div>
    </div>
  );
}
