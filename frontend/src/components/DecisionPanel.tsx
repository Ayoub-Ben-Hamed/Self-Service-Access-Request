import { useId, useState } from "react";

import { api, ApiError } from "../api/client";
import type { AccessRequest } from "../api/types";
import { ErrorNotice } from "./ui";

/** Approve or deny. Deny needs a note; the server checks every rule again. */
export function DecisionPanel({
  request,
  onDecided,
  onStale,
}: {
  request: AccessRequest;
  onDecided: (message: string) => void;
  onStale: () => void;
}) {
  const noteId = useId();
  const hintId = useId();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<"approve" | "deny" | null>(null);
  const [noteError, setNoteError] = useState<string | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  async function decide(decision: "approve" | "deny") {
    const trimmed = note.trim();
    if (decision === "deny" && !trimmed) {
      setNoteError("Add a note so the requester knows why.");
      return;
    }
    setNoteError(null);
    setError(null);
    setBusy(decision);
    try {
      await api.decide(request.id, { decision, ...(trimmed ? { note: trimmed } : {}) });
      onDecided(
        decision === "approve"
          ? "Approved. Provisioning in Okta has started; the status below shows the outcome."
          : "Denied. The requester can see your note.",
      );
    } catch (err) {
      setError(err as ApiError);
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="panel panel--decision" aria-labelledby="decision-title">
      <h2 id="decision-title" className="panel__title">
        Your decision
      </h2>
      <label htmlFor={noteId} className="field-label">
        Note to the requester
      </label>
      <p id={hintId} className="field-hint">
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
        <p className="field-error" role="alert">
          {noteError}
        </p>
      )}
      {error && <ErrorNotice error={error} onRetry={error.code === "invalid_transition" ? onStale : undefined} />}
      {error?.code === "invalid_transition" && (
        <p className="small">Someone changed this request in the meantime. Use Try again to reload it.</p>
      )}
      <div className="form__actions">
        <button
          type="button"
          className="button button--danger"
          onClick={() => decide("deny")}
          disabled={busy !== null}
        >
          {busy === "deny" ? "Denying..." : "Deny"}
        </button>
        <button type="button" className="button" onClick={() => decide("approve")} disabled={busy !== null}>
          {busy === "approve" ? "Approving..." : "Approve"}
        </button>
      </div>
    </section>
  );
}
