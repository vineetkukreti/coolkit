import { useState, useRef, useEffect } from "react";
import {
  Search,
  MapPin,
  Briefcase,
  CheckCircle,
  XCircle,
  ExternalLink,
  Undo2,
  RefreshCw,
  Bookmark,
  Check,
  FileText,
} from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { useToast } from "../components/Toast";
import Button, { buttonClass } from "../components/ui/Button";
import { EmptyState, ErrorState } from "../components/ui/States";
import { SEARCHED_KEY } from "../lib/journey";

const PLATFORMS = ["LinkedIn", "Naukri", "Wellfound"];

function MatchBadge({ score }) {
  if (score >= 80) {
    return (
      <span className="inline-flex items-center px-2 py-0.5 rounded-md text-xs font-semibold bg-success-bg text-success">
        {score}%
      </span>
    );
  }
  if (score >= 60) {
    return (
      <span className="inline-flex items-center px-2 py-0.5 rounded-md text-xs font-semibold bg-warning-bg text-warning">
        {score}%
      </span>
    );
  }
  return (
    <span className="inline-flex items-center px-2 py-0.5 rounded-md text-xs font-semibold text-fg-muted bg-bg-tertiary">
      {score}%
    </span>
  );
}

function PlatformChip({ label, active, onClick }) {
  return (
    <button
      onClick={onClick}
      className={`px-3 py-1 rounded-full text-sm font-medium border transition-all duration-150 cursor-pointer ${
        active
          ? "border-accent bg-accent-bg text-accent"
          : "border-border bg-bg-tertiary text-fg-secondary hover:border-fg-muted"
      }`}
    >
      {label}
    </button>
  );
}

function Spinner({ size = 16 }) {
  return (
    <svg
      className="animate-spin"
      style={{ width: size, height: size }}
      viewBox="0 0 24 24"
      fill="none"
    >
      <circle
        className="opacity-25"
        cx="12"
        cy="12"
        r="10"
        stroke="currentColor"
        strokeWidth="4"
      />
      <path
        className="opacity-75"
        fill="currentColor"
        d="M4 12a8 8 0 018-8v8z"
      />
    </svg>
  );
}

export default function JobSearch() {
  const { toast } = useToast();
  const [params] = useSearchParams();
  const autoRan = useRef(false);
  const [prefillNote, setPrefillNote] = useState("");
  const [saved, setSaved] = useState(() => new Set());

  const [keywords, setKeywords] = useState("");
  const [location, setLocation] = useState("");
  const [maxJobs, setMaxJobs] = useState(20);
  const [activePlatforms, setActivePlatforms] = useState(new Set(PLATFORMS));
  const [jobs, setJobs] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [searched, setSearched] = useState(false);
  const [searchError, setSearchError] = useState(null);
  const [livenessRunning, setLivenessRunning] = useState(false);

  // Per-row action loading state: { [url]: 'apply' | 'skip' | 'queue' | null }
  const [rowLoading, setRowLoading] = useState({});

  // Undo skip — stores { job, timeoutId }
  const skipUndoRef = useRef({});

  useEffect(() => {
    return () => {
      Object.values(skipUndoRef.current).forEach(({ timeoutId }) => clearTimeout(timeoutId))
    }
  }, [])

  function togglePlatform(platform) {
    setActivePlatforms((prev) => {
      const next = new Set(prev);
      if (next.has(platform)) {
        if (next.size === 1) return prev;
        next.delete(platform);
      } else {
        next.add(platform);
      }
      return next;
    });
  }

  // Prefill from the URL (?q=&loc=), else from the career profile. ?auto=1 runs the search once.
  useEffect(() => {
    let cancelled = false;
    const q = params.get("q") || "";
    const loc = params.get("loc") || "";
    const auto = params.get("auto") === "1";
    async function init() {
      let kw = q;
      let where = loc;
      if (!kw && !where) {
        try {
          const r = await api.getCareerProfile();
          kw = r.profile?.target_roles?.[0] || "";
          where = r.profile?.locations?.[0] || "";
          if (kw && !cancelled) setPrefillNote("Filled in from your job preferences.");
        } catch { /* no profile yet: leave blank */ }
      }
      if (cancelled) return;
      if (kw) setKeywords(kw);
      if (where) setLocation(where);
      if (auto && kw && !autoRan.current) {
        autoRan.current = true;
        runSearch(kw, where);
      }
    }
    init();
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params.get("q"), params.get("loc"), params.get("auto")]);

  async function handleSave(job) {
    setRowState(job.url, "save");
    try {
      const r = await api.saveJob(job);
      setSaved((prev) => new Set(prev).add(job.url));
      toast({
        type: "success",
        title: r?.status === "duplicate" ? "Already in your pipeline" : "Saved to pipeline",
        description: `${job.title} at ${job.company || "Unknown"}`,
      });
    } catch (err) {
      toast({ type: "error", title: "Could not save job", description: err?.message || "Please try again." });
    } finally {
      setRowState(job.url, null);
    }
  }

  function handleSearch(e) {
    e.preventDefault();
    if (!keywords.trim()) return;
    runSearch(keywords, location);
  }

  async function runSearch(kw, where) {
    setLoading(true);
    setSearched(true);
    setSearchError(null);
    setJobs([]);
    setTotal(0);
    try {
      const result = await api.searchJobs({
        keywords: kw.trim(),
        location: where.trim(),
        platforms: Array.from(activePlatforms),
        max_jobs: Number(maxJobs),
      });
      setJobs(result.jobs || []);
      setTotal(result.total || 0);
      localStorage.setItem(SEARCHED_KEY, "true");
    } catch (err) {
      setSearchError(err?.message || "Search failed. Please try again.");
      toast({
        type: "error",
        title: "Search failed",
        description: err?.message || "Could not fetch jobs. Check your connection.",
      });
    } finally {
      setLoading(false);
    }
  }

  function setRowState(url, state) {
    setRowLoading((prev) => ({ ...prev, [url]: state }));
  }

  async function handleApply(job) {
    setRowState(job.url, "apply");
    try {
      // Open the job URL in a new tab
      const win = window.open(job.url, "_blank");
      if (win) win.opener = null;

      // Mark as applied in the backend
      await api.markApplied({
        url: job.url,
        title: job.title,
        company: job.company,
        location: job.location,
        platform: job.platform,
      });

      setJobs((prev) => prev.filter((j) => j.url !== job.url));
      toast({
        type: "success",
        title: "Marked as applied",
        description: `${job.title} at ${job.company || "Unknown"}`,
      });
    } catch (err) {
      toast({
        type: "error",
        title: "Could not mark as applied",
        description: err?.message || "Please try again.",
      });
    } finally {
      setRowState(job.url, null);
    }
  }

  function handleSkip(job) {
    // Optimistically remove job
    setJobs((prev) => prev.filter((j) => j.url !== job.url));

    // Show undo toast — we implement undo by re-inserting the job
    // We use a ref to track the commit timeout
    let undone = false;

    const doCommit = async () => {
      if (undone) return;
      try {
        await api.markSkipped({
          url: job.url,
          title: job.title,
          company: job.company,
          location: job.location,
          platform: job.platform,
        });
      } catch (err) {
        toast({
          type: "error",
          title: "Could not skip job",
          description: err?.message || "Please try again.",
        });
        // Re-insert if commit failed
        setJobs((prev) => {
          const exists = prev.some((j) => j.url === job.url);
          return exists ? prev : [...prev, job];
        });
      }
    };

    // We can't easily hook into toast's action button with the current Toast
    // implementation, so we show an info toast and re-insert if user acts within 5s.
    // The undo mechanism is triggered by a separate "Undo" in-page mechanism.
    // Since the Toast doesn't support action buttons, we show the message only.
    const tid = setTimeout(doCommit, 5000);

    skipUndoRef.current[job.url] = {
      job,
      timeoutId: tid,
      undone: false,
      doCommit,
      cancel: () => {
        clearTimeout(tid);
        skipUndoRef.current[job.url].undone = true;
        undone = true;
      },
    };

    toast({
      type: "warning",
      title: "Job skipped",
      description: `"${job.title}" will be skipped in 5 seconds.`,
    });
  }

  const filteredJobs = jobs.filter((j) => activePlatforms.has(j.platform));

  return (
    <div className="text-text-primary font-sans px-8 py-6 max-w-7xl">
      {/* Search Form */}
      <form onSubmit={handleSearch} className="mb-4">
        <div className="flex items-center gap-3">
          {/* Keywords */}
          <div className="flex-1 relative">
            <Search
              className="absolute left-3 top-1/2 -translate-y-1/2 text-fg-muted"
              size={16}
            />
            <input
              type="text"
              placeholder="Keywords, job title, skills..."
              value={keywords}
              onChange={(e) => setKeywords(e.target.value)}
              className="w-full pl-9 pr-4 py-2.5 bg-bg-tertiary border border-border rounded-lg text-fg-primary placeholder-fg-muted text-sm focus:outline-none focus:border-accent transition-colors"
            />
          </div>

          {/* Location */}
          <div className="relative" style={{ width: 200 }}>
            <MapPin
              className="absolute left-3 top-1/2 -translate-y-1/2 text-fg-muted"
              size={16}
            />
            <input
              type="text"
              placeholder="Location"
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              className="w-full pl-9 pr-4 py-2.5 bg-bg-tertiary border border-border rounded-lg text-fg-primary placeholder-fg-muted text-sm focus:outline-none focus:border-accent transition-colors"
            />
          </div>

          {/* Max Jobs */}
          <div className="relative" style={{ width: 120 }}>
            <Briefcase
              className="absolute left-3 top-1/2 -translate-y-1/2 text-fg-muted"
              size={16}
            />
            <input
              type="number"
              min={1}
              max={100}
              placeholder="Max Jobs"
              value={maxJobs}
              onChange={(e) => setMaxJobs(e.target.value)}
              className="w-full pl-9 pr-3 py-2.5 bg-bg-tertiary border border-border rounded-lg text-fg-primary placeholder-fg-muted text-sm focus:outline-none focus:border-accent transition-colors"
            />
          </div>

          {/* Search Button */}

          <button
            type="submit"
            disabled={loading}
            className="px-5 py-2.5 bg-accent hover:bg-accent-hover text-on-accent font-semibold rounded-lg text-sm transition-colors disabled:opacity-60 disabled:cursor-not-allowed flex items-center gap-2 cursor-pointer"
          >
            {loading ? (
              <>
                <Spinner size={16} />
                Searching...
              </>
            ) : (
              <>
                <Search size={16} />
                Search
              </>
            )}
          </button>
        </div>
      </form>

      {/* Filter Chips Row */}
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <span className="text-fg-muted text-sm font-medium">Platforms:</span>
          <div className="flex items-center gap-2">
            {PLATFORMS.map((p) => (
              <PlatformChip
                key={p}
                label={p}
                active={activePlatforms.has(p)}
                onClick={() => togglePlatform(p)}
              />
            ))}
          </div>
        </div>
        <div className="flex items-center gap-3">
        {prefillNote && !searched && <span className="text-[13px] text-text-secondary">{prefillNote}</span>}
        {searched && !loading && !searchError && (
          <span className="text-fg-muted text-sm">
            Showing{" "}
            <span className="text-fg-secondary font-semibold">
              {filteredJobs.length}
            </span>{" "}
            results
          </span>
        )}
        <button
          onClick={async () => {
            setLivenessRunning(true);
            try {
              const res = await api.livenessScan();
              toast({ title: `Liveness scan complete`, description: `${res.checked || 0} checked, ${res.active || 0} active`, type: "success" });
            } catch (e) {
              toast({ title: "Scan failed", description: e.message, type: "error" });
            } finally {
              setLivenessRunning(false);
            }
          }}
          disabled={livenessRunning}
          title="Check whether saved job links are still open" className="inline-flex items-center gap-1.5 h-8 px-3 rounded-md border border-border text-text-secondary text-sm hover:text-text-primary hover:bg-surface-2 transition-colors disabled:opacity-40"
        >
          {livenessRunning ? <RefreshCw size={14} className="animate-spin" /> : <CheckCircle size={14} />}
          {livenessRunning ? "Checking..." : "Check links still open"}
        </button>
        </div>
      </div>

      {/* Results Table Card */}
      <div className="bg-bg-secondary border border-border rounded-2xl overflow-hidden">
        {/* Loading */}
        {loading && (
          <div className="flex flex-col items-center justify-center py-20 text-fg-muted">
            <Spinner size={32} />
            <p className="text-sm mt-4">Searching for jobs...</p>
          </div>
        )}

        {/* Not yet searched */}
        {!loading && !searched && (
          <EmptyState
            icon={Search}
            title="Search for jobs"
            description="Type a job title and a place, then press Search. Each result gets a match score against your profile. Save the good ones to your pipeline."
          />
        )}

        {/* Error state */}
        {!loading && searched && searchError && (
          <ErrorState
            title="Couldn't search for jobs"
            description={searchError}
            onRetry={() => runSearch(keywords, location)}
          />
        )}

        {/* Empty results */}
        {!loading && searched && !searchError && filteredJobs.length === 0 && (
          <EmptyState
            icon={Briefcase}
            title="No jobs found"
            description="Try a broader job title, a different location, or turn on more platforms."
          />
        )}

        {/* Table */}
        {!loading && !searchError && filteredJobs.length > 0 && (
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-bg-tertiary border-b border-border">
                <th className="text-left px-5 py-3 text-fg-muted font-semibold tracking-wide uppercase text-xs">
                  Job Title
                </th>
                <th className="text-left px-5 py-3 text-fg-muted font-semibold tracking-wide uppercase text-xs">
                  Company
                </th>
                <th className="text-left px-5 py-3 text-fg-muted font-semibold tracking-wide uppercase text-xs">
                  Location
                </th>
                <th className="text-left px-5 py-3 text-fg-muted font-semibold tracking-wide uppercase text-xs">
                  Match
                </th>
                <th className="text-left px-5 py-3 text-fg-muted font-semibold tracking-wide uppercase text-xs">
                  Platform
                </th>
                <th className="text-right px-5 py-3 text-fg-muted font-semibold tracking-wide uppercase text-xs">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody>
              {filteredJobs.map((job, idx) => {
                const rowState = rowLoading[job.url] || null;
                const isRowBusy = rowState !== null;

                return (
                  <tr
                    key={job.url || idx}
                    className="border-b border-border last:border-0 hover:bg-bg-tertiary/50 transition-colors"
                  >
                    {/* Job Title */}
                    <td className="px-5 py-4 max-w-xs">
                      <a
                        href={job.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="font-semibold text-fg-primary hover:text-accent transition-colors line-clamp-1"
                      >
                        {job.title}
                      </a>
                      {job.matched_skills && job.matched_skills.length > 0 && (
                        <p className="text-fg-muted text-xs mt-0.5 line-clamp-1">
                          {job.matched_skills.join(", ")}
                        </p>
                      )}
                    </td>

                    {/* Company */}
                    <td className="px-5 py-4 text-fg-secondary whitespace-nowrap">
                      {job.company || "—"}
                    </td>

                    {/* Location */}
                    <td className="px-5 py-4 text-fg-secondary whitespace-nowrap">
                      {job.location || "—"}
                    </td>

                    {/* Match */}
                    <td className="px-5 py-4">
                      {job.match_score !== undefined &&
                      job.match_score !== null ? (
                        <MatchBadge score={job.match_score} />
                      ) : (
                        <span className="text-fg-muted">—</span>
                      )}
                    </td>

                    {/* Platform */}
                    <td className="px-5 py-4 text-fg-secondary whitespace-nowrap">
                      {job.platform || "—"}
                    </td>

                    {/* Actions */}
                    <td className="px-5 py-4">
                      <div className="flex items-center justify-end gap-2">
                        {/* Save to pipeline: the main per-row action */}
                        {saved.has(job.url) ? (
                          <span className="inline-flex items-center gap-1.5 h-7 px-2 text-xs font-medium text-text-secondary">
                            <Check size={14} aria-hidden="true" /> Saved
                          </span>
                        ) : (
                          <Button
                            size="sm"
                            icon={Bookmark}
                            loading={rowState === "save"}
                            disabled={isRowBusy}
                            onClick={() => handleSave(job)}
                            aria-label={`Save ${job.title} to pipeline`}
                          >
                            Save to pipeline
                          </Button>
                        )}

                        {/* Prepare the application in Apply Studio (creates the pipeline lead) */}
                        <Link
                          to={`/studio?${new URLSearchParams({ url: job.url || "", title: job.title || "", company: job.company || "", location: job.location || "" })}`}
                          className={buttonClass({ variant: "ghost", size: "sm" })}
                          aria-label={`Prepare application for ${job.title}`}
                        >
                          <FileText size={16} aria-hidden="true" /> Prepare application
                        </Link>

                        {/* Open the posting and record it as applied */}
                        <Button
                          size="sm"
                          variant="ghost"
                          icon={ExternalLink}
                          loading={rowState === "apply"}
                          disabled={isRowBusy}
                          onClick={() => handleApply(job)}
                          title="Opens the job posting in a new tab and marks it as applied"
                        >
                          Open &amp; mark applied
                        </Button>

                        {/* Skip */}
                        <Button
                          size="sm"
                          variant="ghost"
                          icon={XCircle}
                          disabled={isRowBusy}
                          onClick={() => handleSkip(job)}
                        >
                          Skip
                        </Button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
