import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api, ApiError } from "../api/client";
import type { Resource } from "../api/types";
import { announceChange } from "../lib/events";
import { JUSTIFICATION_MAX, JUSTIFICATION_MIN } from "../lib/format";
import { Icon } from "./Icon";
import { useToast } from "./Toast";
import { ErrorNotice, RouteBullet, TypeLabel } from "./ui";

/** Side sheet to request one resource. A native modal dialog: focus stays inside,
 *  Esc and the backdrop close it, and focus returns to where it came from. */
export function RequestDrawer({ resource, onClose }: { resource: Resource; onClose: () => void }) {
  const titleId = useId();
  const fieldId = useId();
  const hintId = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const navigate = useNavigate();
  const toast = useToast();

  const [justification, setJustification] = useState("");
  const [touched, setTouched] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const node = dialog.current;
    if (node && !node.open) node.showModal();
    textarea.current?.focus();
    return () => {
      if (node?.open) node.close();
      opener?.focus?.();
    };
  }, []);

  const length = justification.trim().length;
  const problem =
    length < JUSTIFICATION_MIN
      ? `Write at least ${JUSTIFICATION_MIN} characters so the approver understands why.`
      : length > JUSTIFICATION_MAX
        ? `Keep it under ${JUSTIFICATION_MAX} characters.`
        : null;
  const showProblem = touched && problem;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setTouched(true);
    if (problem) {
      textarea.current?.focus();
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const created = await api.createRequest(resource.id, justification.trim());
      toast({
        tone: "success",
        title: "Request submitted",
        body: `${created.approver?.display_name ?? "Your approver"} will review it.`,
      });
      announceChange();
      navigate(`/requests/${created.id}`);
    } catch (err) {
      setError(err as ApiError);
      setSubmitting(false);
    }
  }

  return (
    <dialog
      ref={dialog}
      className="sheet"
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === dialog.current) onClose();
      }}
    >
      <div className="sheet__panel">
        <div className="sheet__head">
          <RouteBullet type={resource.type} name={resource.name} size="lg" />
          <div className="sheet__title">
            <h2 id={titleId}>Request {resource.name}</h2>
            <p className="sheet__meta">
              <TypeLabel type={resource.type} />
              <span aria-hidden="true"> · </span>
              <code>{resource.okta_id}</code>
            </p>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            <Icon name="x" size={20} />
          </button>
        </div>

        <form className="sheet__body" onSubmit={submit} noValidate>
          {resource.description && <p className="sheet__description">{resource.description}</p>}

          <div className="field">
            <label htmlFor={fieldId} className="field__label">
              Why do you need it?
            </label>
            <p id={hintId} className="field__hint">
              Name the task, project or ticket. Your approver reads this before deciding.
            </p>
            <textarea
              ref={textarea}
              id={fieldId}
              rows={5}
              value={justification}
              placeholder="Preparing the Q4 budget review (ticket FIN-482)"
              onChange={(e) => setJustification(e.target.value)}
              onBlur={() => length > 0 && setTouched(true)}
              aria-describedby={`${hintId} ${fieldId}-foot`}
              aria-invalid={showProblem ? true : undefined}
              maxLength={JUSTIFICATION_MAX + 200}
            />
            <div className="field__foot" id={`${fieldId}-foot`}>
              <span className={showProblem ? "field__error" : "field__hint"} aria-live="polite">
                {showProblem ? problem : `At least ${JUSTIFICATION_MIN} characters`}
              </span>
              <span
                className={`counter${length >= JUSTIFICATION_MIN ? " counter--ok" : ""}${length > JUSTIFICATION_MAX ? " counter--over" : ""}`}
              >
                {length}/{JUSTIFICATION_MAX}
              </span>
            </div>
          </div>

          <div className="next-route">
            <p className="label">What happens next</p>
            <ol>
              <li>Your approver reviews it. You never approve your own request.</li>
              <li>
                {resource.type === "app"
                  ? "On approval, Okta assigns you to the app."
                  : "On approval, Okta adds you to the group."}
              </li>
              <li>You follow every step on the request page.</li>
            </ol>
          </div>

          {error && <ErrorNotice error={error} />}
          {error?.code === "duplicate_open_request" && (
            <Link to="/requests" className="arrow-link">
              See your open requests
              <Icon name="arrowRight" size={15} />
            </Link>
          )}

          <div className="sheet__actions">
            <button type="button" className="btn btn--secondary" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn--primary" disabled={submitting}>
              {submitting ? <Icon name="spinner" size={16} className="spin" /> : <Icon name="send" size={16} />}
              {submitting ? "Submitting" : "Submit request"}
            </button>
          </div>
        </form>
      </div>
    </dialog>
  );
}
