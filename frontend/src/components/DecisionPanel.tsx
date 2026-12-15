import { useId, useState } from "react";

import { api, ApiError } from "../api/client";
import type { AccessRequest } from "../api/types";
import { announceChange } from "../lib/events";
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
  const action = request.resource.type === "app" ? "assigns" : "adds";
  const target = request.resource.type === "app" ? "to the app" : "to the group";

  async function decide(decision: "approve" | "deny") {
    const trimmed = note.trim();
    if (decision === "deny" && !trimmed) {
      setNoteError(`A note is required to deny, so ${request.requester.display_name} knows why.`);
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
          : { tone: "info", title: "Denied", body: "The requester can read your note." },
      );
      announceChange();
      onDecided();
    } catch (err) {
      setError(err as ApiError);
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="panel panel--decision" aria-labelledby="decision-title">
      <div className="panel__head">
        <h2 id="decision-title">Your decision</h2>
        <span className="tag tag--warning">Assigned to you</span>
      </div>
      <h3 className="label">Why {request.requester.display_name} needs it</h3>
      <blockquote className="quote">{request.justification}</blockquote>
      <p className="panel__lede panel__lede--after">
        Approving {action} {request.requester.display_name} {target} in Okta right away.
      </p>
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
          onChange={(e) => {
            setNote(e.target.value);
            if (e.target.value.trim()) setNoteError(null);
          }}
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
        <p className="small muted">Someone changed this request in the meantime. Try again reloads it.</p>
      )}
      <div className="panel__actions">
        <button type="button" className="btn btn--danger" onClick={() => decide("deny")} disabled={busy !== null}>
          {busy === "deny" ? <Icon name="spinner" size={16} className="spin" /> : <Icon name="ban" size={16} />}
          Deny
        </button>
        <button type="button" className="btn btn--approve" onClick={() => decide("approve")} disabled={busy !== null}>
          {busy === "approve" ? <Icon name="spinner" size={16} className="spin" /> : <Icon name="check" size={16} />}
          Approve
        </button>
      </div>
    </section>
  );
}
