import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api, ApiError } from "../api/client";
import type { Resource } from "../api/types";
import { JUSTIFICATION_MAX, JUSTIFICATION_MIN } from "../lib/format";
import { Icon } from "./Icon";
import { useToast } from "./Toast";
import { ErrorNotice, ResourceIcon, TypeLabel } from "./ui";

/** Slide-over form to request one resource. Esc or the backdrop closes it. */
export function RequestDrawer({ resource, onClose }: { resource: Resource; onClose: () => void }) {
  const titleId = useId();
  const fieldId = useId();
  const hintId = useId();
  const textarea = useRef<HTMLTextAreaElement>(null);
  const navigate = useNavigate();
  const toast = useToast();

  const [justification, setJustification] = useState("");
  const [touched, setTouched] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  useEffect(() => {
    textarea.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const length = justification.trim().length;
  const problem =
    length < JUSTIFICATION_MIN
      ? `Write at least ${JUSTIFICATION_MIN} characters so the approver understands why.`
      : length > JUSTIFICATION_MAX
        ? `Keep it under ${JUSTIFICATION_MAX} characters.`
        : null;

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
      navigate(`/requests/${created.id}`);
    } catch (err) {
      setError(err as ApiError);
      setSubmitting(false);
    }
  }

  return (
    <div className="drawer-layer">
      <div className="drawer-backdrop" onClick={onClose} aria-hidden="true" />
      <div className="drawer" role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <div className="drawer__head">
          <ResourceIcon type={resource.type} size="lg" />
          <div className="drawer__title">
            <h2 id={titleId}>Request {resource.name}</h2>
            <TypeLabel type={resource.type} />
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            <Icon name="x" size={20} />
          </button>
        </div>

        <form className="drawer__body" onSubmit={submit} noValidate>
          {resource.description && <p className="drawer__description">{resource.description}</p>}

          <ol className="next-steps" aria-label="What happens next">
            <li>
              <Icon name="user" size={16} /> Your approver reviews the request
            </li>
            <li>
              <Icon name="shield" size={16} />{" "}
              {resource.type === "app"
                ? "Okta assigns you to the app automatically"
                : "Okta adds you to the group automatically"}
            </li>
            <li>
              <Icon name="check" size={16} /> You see the result here and get notified
            </li>
          </ol>

          <div className="field">
            <label htmlFor={fieldId} className="field__label">
              Why do you need it?
            </label>
            <p id={hintId} className="field__hint">
              Name the task, project or ticket. The approver reads this.
            </p>
            <textarea
              ref={textarea}
              id={fieldId}
              rows={5}
              value={justification}
              placeholder="e.g. Preparing the Q4 budget review (ticket FIN-482)"
              onChange={(e) => setJustification(e.target.value)}
              onBlur={() => setTouched(true)}
              aria-describedby={hintId}
              aria-invalid={touched && problem ? true : undefined}
              maxLength={JUSTIFICATION_MAX + 200}
            />
            <div className="field__foot">
              <span className={touched && problem ? "field__error" : "field__hint"} aria-live="polite">
                {touched && problem ? problem : `At least ${JUSTIFICATION_MIN} characters`}
              </span>
              <span className={`counter${length > JUSTIFICATION_MAX ? " counter--over" : ""}`}>
                {length}/{JUSTIFICATION_MAX}
              </span>
            </div>
          </div>

          {error && <ErrorNotice error={error} />}
          {error?.code === "duplicate_open_request" && (
            <Link to="/requests" className="link">
              See your open requests <Icon name="chevronRight" size={14} />
            </Link>
          )}

          <div className="drawer__actions">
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
    </div>
  );
}
