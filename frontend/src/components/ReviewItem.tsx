import { useId, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { api, ApiError } from "../api/client";
import type { AccessRequest } from "../api/types";
import { announceChange } from "../lib/events";
import { FROM_APPROVALS } from "../lib/nav";
import { formatDate, timeAgo } from "../lib/format";
import { Icon } from "./Icon";
import { useToast } from "./Toast";
import { ErrorNotice, RouteBullet, TypeLabel } from "./ui";

/** One request waiting for the approver. Approve in one click; Deny opens a note inline,
 *  so the queue can be worked without leaving the page. */
export function ReviewItem({ request, onDecided }: { request: AccessRequest; onDecided: () => void }) {
  const toast = useToast();
  const noteId = useId();
  const note = useRef<HTMLTextAreaElement>(null);
  const [busy, setBusy] = useState<"approve" | "deny" | null>(null);
  const [denying, setDenying] = useState(false);
  const [text, setText] = useState("");
  const [noteError, setNoteError] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const who = request.requester.display_name;

  async function decide(decision: "approve" | "deny") {
    const trimmed = text.trim();
    if (decision === "deny" && !trimmed) {
      setNoteError(true);
      note.current?.focus();
      return;
    }
    setBusy(decision);
    setError(null);
    try {
      await api.decide(request.id, { decision, ...(decision === "deny" ? { note: trimmed } : {}) });
      toast(
        decision === "approve"
          ? { tone: "success", title: `Approved request ${request.id}`, body: `Okta is granting ${request.resource.name} to ${who}.` }
          : { tone: "info", title: `Denied request ${request.id}`, body: `${who} can read your note.` },
      );
      announceChange();
      onDecided();
    } catch (err) {
      setError(err as ApiError);
      setBusy(null);
    }
  }

  return (
    <li className={`queue-item${denying ? " queue-item--denying" : ""}`}>
      <div className="queue-item__main">
        <RouteBullet type={request.resource.type} name={request.resource.name} />
        <div className="queue-item__text">
          <p className="queue-item__headline">
            <strong>{who}</strong> wants{" "}
            <Link to={`/requests/${request.id}`} state={FROM_APPROVALS} className="queue-item__resource">
              {request.resource.name}
            </Link>{" "}
            <TypeLabel type={request.resource.type} />
          </p>
          <p className="queue-item__why">{request.justification}</p>
          <p className="queue-item__meta">
            <span className="num">#{request.id}</span>
            <span aria-hidden="true"> · </span>
            <time dateTime={request.requested_at} title={formatDate(request.requested_at)}>
              {timeAgo(request.requested_at)}
            </time>
            <span aria-hidden="true"> · </span>
            {request.requester.email}
          </p>
        </div>
        {!denying && (
          <div className="queue-item__actions">
            <button
              type="button"
              className="btn btn--secondary"
              onClick={() => {
                setDenying(true);
                window.setTimeout(() => note.current?.focus(), 0);
              }}
              disabled={busy !== null}
            >
              Deny
            </button>
            <button type="button" className="btn btn--approve" onClick={() => decide("approve")} disabled={busy !== null}>
              {busy === "approve" ? <Icon name="spinner" size={16} className="spin" /> : <Icon name="check" size={16} />}
              Approve
            </button>
          </div>
        )}
      </div>

      {denying && (
        <form
          className="queue-item__deny"
          onSubmit={(e) => {
            e.preventDefault();
            void decide("deny");
          }}
        >
          <label htmlFor={noteId} className="field__label">
            Why are you denying it? {who} will read this.
          </label>
          <textarea
            ref={note}
            id={noteId}
            rows={2}
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              if (e.target.value.trim()) setNoteError(false);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                e.preventDefault();
                void decide("deny");
              }
              if (e.key === "Escape") setDenying(false);
            }}
            aria-invalid={noteError || undefined}
            maxLength={1000}
            placeholder="Travel receipts go through Concur, not Expense App."
          />
          {noteError && (
            <p className="field__error" role="alert">
              A note is required to deny, so the requester knows why.
            </p>
          )}
          <div className="queue-item__deny-actions">
            <button
              type="button"
              className="btn btn--ghost"
              onClick={() => {
                setDenying(false);
                setNoteError(false);
              }}
              disabled={busy !== null}
            >
              Cancel
            </button>
            <button type="submit" className="btn btn--danger" disabled={busy !== null}>
              {busy === "deny" ? <Icon name="spinner" size={16} className="spin" /> : <Icon name="ban" size={16} />}
              Deny request
            </button>
          </div>
        </form>
      )}
      {error && <ErrorNotice error={error} onRetry={error.code === "invalid_transition" ? onDecided : undefined} />}
    </li>
  );
}
