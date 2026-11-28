import { Link } from "react-router-dom";
import { Bookmark, Check, ExternalLink, XCircle } from "lucide-react";
import Button from "../ui/Button";

/** Fit 0–10 from the career-profile scorer; null when the profile is incomplete. */
export function FitBadge({ fit }) {
  if (fit === null || fit === undefined) {
    return <span className="text-text-tertiary">—</span>;
  }
  const tone =
    fit >= 7 ? "bg-success-bg text-success" : fit >= 5 ? "bg-warning-bg text-warning" : "bg-surface-2 text-text-secondary";
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-[4px] text-xs font-medium tabular-nums ${tone}`}>
      {Number(fit).toFixed(1)}
    </span>
  );
}

/** Where results came from: "Lever boards 10 · Himalayas 1 · Euraxess failed". */
export function ProviderSummary({ providers }) {
  if (!providers?.length) return null;
  const withResults = providers.filter((p) => p.count > 0);
  const failed = providers.filter((p) => p.error);
  return (
    <p className="text-xs text-text-secondary">
      <span className="font-medium">Sources:</span>{" "}
      {withResults.length
        ? withResults.map((p) => `${p.name} ${p.count}`).join(" · ")
        : `searched ${providers.length} sources, none matched`}
      {failed.length > 0 && (
        <span className="text-text-tertiary" title={failed.map((p) => `${p.name}: ${p.error}`).join("\n")}>
          {" "}· {failed.length} unavailable
        </span>
      )}
    </p>
  );
}

/** Sites we don't scrape: plain links, never counted as results. */
export function SearchLinksRow({ links }) {
  if (!links?.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-3 text-xs text-text-secondary">
      <span>Also search on:</span>
      {links.map((l) => (
        <a
          key={l.name}
          href={l.url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 text-text-primary underline-offset-2 hover:underline"
        >
          {l.name} <ExternalLink size={12} aria-hidden="true" />
        </a>
      ))}
      <span className="text-text-tertiary">(opens the site, not counted above)</span>
    </div>
  );
}

const TH = "text-left px-5 py-3 text-text-secondary font-medium uppercase text-xs";

export function ResultsTable({ jobs, saved, rowLoading, onSave, onApply, onSkip }) {
  return (
    <table className="w-full text-[13px]">
      <thead>
        <tr className="bg-surface-2 border-b border-border">
          <th className={TH}>Job title</th>
          <th className={TH}>Company</th>
          <th className={TH}>Location</th>
          <th className={TH}>Fit</th>
          <th className={TH}>Source</th>
          <th className={`${TH} text-right`}>Actions</th>
        </tr>
      </thead>
      <tbody>
        {jobs.map((job, idx) => {
          const rowState = rowLoading[job.url] || null;
          const busy = rowState !== null;
          return (
            <tr key={job.url || idx} className="border-b border-border-subtle last:border-0 hover:bg-surface-2/50">
              <td className="px-5 py-3 max-w-xs">
                <a
                  href={job.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="font-medium text-text-primary hover:underline line-clamp-1"
                >
                  {job.title}
                </a>
                {job.top_reason && (
                  <p className="text-text-secondary text-xs mt-0.5 line-clamp-1" title={job.top_reason}>
                    {job.top_reason}
                  </p>
                )}
              </td>
              <td className="px-5 py-3 text-text-secondary whitespace-nowrap">{job.company || "—"}</td>
              <td className="px-5 py-3 text-text-secondary max-w-[180px] truncate" title={job.location}>
                {job.location || "—"}
              </td>
              <td className="px-5 py-3">
                <FitBadge fit={job.fit} />
              </td>
              <td className="px-5 py-3 whitespace-nowrap">
                <span className="inline-flex items-center px-2 py-0.5 rounded-[4px] text-xs font-medium bg-surface-2 text-text-secondary">
                  {job.provider || job.platform || "—"}
                </span>
              </td>
              <td className="px-5 py-3">
                <div className="flex items-center justify-end gap-2">
                  {saved.has(job.url) ? (
                    <span className="inline-flex items-center gap-1.5 h-7 px-2 text-xs font-medium text-text-secondary whitespace-nowrap">
                      <Check size={14} aria-hidden="true" /> Saved ·{" "}
                      <Link to="/pipeline?stage=saved" className="text-text-primary underline-offset-2 hover:underline">
                        View in pipeline
                      </Link>
                    </span>
                  ) : (
                    <Button
                      size="sm"
                      icon={Bookmark}
                      loading={rowState === "save"}
                      disabled={busy}
                      onClick={() => onSave(job)}
                      aria-label={`Save ${job.title} to pipeline`}
                    >
                      Save
                    </Button>
                  )}
                  <Button
                    size="sm"
                    variant="ghost"
                    icon={ExternalLink}
                    loading={rowState === "apply"}
                    disabled={busy}
                    onClick={() => onApply(job)}
                    title="Opens the job posting in a new tab and marks it as applied"
                  >
                    Open &amp; mark applied
                  </Button>
                  <Button size="sm" variant="ghost" icon={XCircle} disabled={busy} onClick={() => onSkip(job)}>
                    Skip
                  </Button>
                </div>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
