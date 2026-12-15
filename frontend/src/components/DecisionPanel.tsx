import { useId, useState } from "react";

import { api, ApiError } from "../api/client";
import type { AccessRequest } from "../api/types";
import { Icon } from "./Icon";
import { useToast } from "./Toast";
import { ErrorNotice } from "./ui";

/** Approve or deny. Deny needs a note; the server checks every rule again. */
export function DecisionPanel({
  request,
  onDecided,
  onStale,
}: {
  request: AccessRequest;
  onDecided: () => void;
  onStale: () => void;
}) {
  const noteId = useId();
  const hintId = useId();
  const toast = useToast();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<"approve" | "deny" | null>(null);
  const [noteError, setNoteError] = useState<string | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  async function decide(decision: "approve" | "deny") {
    const trimmed = note.trim();
    if (decision === "deny" && !trimmed) {
      setNoteError("Add a note so the requester knows why.");
      document.getElementById(noteId)?.focus();
      return;
    }
    setNoteError(null);
    setError(null);
    setBusy(decision);
    try {
      await api.decide(request.id, { decision, ...(trimmed ? { note: trimmed } : {}) });
      toast(
        decision === "approve"
          ? { tone: "success", title: "Approved", body: "Okta provisioning has started." }
          : { tone: "info", title: "Denied", body: "The requester can see your note." },
      );
      onDecided();
    } catch (err) {
      setError(err as ApiError);
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="card card--highlight" aria-labelledby="decision-title">
      <div className="card__head">
        <h2 id="decision-title">Your decision</h2>
        <span className="muted small">Assigned to you</span>
      </div>
      <div className="field">
        <label htmlFor={noteId} className="field__label">
          Note to {request.requester.display_name}
        </label>
        <p id={hintId} className="field__hint">
          Optional when approving, required when denying.
        </p>
        <textarea
          id={noteId}
          rows={3}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          aria-describedby={hintId}
          aria-invalid={noteError ? true : undefined}
          maxLength={1000}
        />
        {noteError && (
          <p className="field__error" role="alert">
            {noteError}
          </p>
        )}
      </div>
      {error && <ErrorNotice error={error} onRetry={error.code === "invalid_transition" ? onStale : undefined} />}
      {error?.code === "invalid_transition" && (
        <p className="small muted">Someone changed this request in the meantime. Use Try again to reload it.</p>
      )}
      <div className="card__actions">
        <button type="button" className="btn btn--danger" onClick={() => decide("deny")} disabled={busy !== null}>
          {busy === "deny" ? <Icon name="spinner" size={16} className="spin" /> : <Icon name="x" size={16} />}
          Deny
        </button>
        <button type="button" className="btn btn--success" onClick={() => decide("approve")} disabled={busy !== null}>
          {busy === "approve" ? <Icon name="spinner" size={16} className="spin" /> : <Icon name="check" size={16} />}
          Approve
        </button>
      </div>
    </section>
  );
}
