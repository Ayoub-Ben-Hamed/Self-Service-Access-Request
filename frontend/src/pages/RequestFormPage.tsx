import { useId, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { api, ApiError } from "../api/client";
import { ErrorNotice, Loading, PageHeader, TypeTag } from "../components/ui";
import { JUSTIFICATION_MAX, JUSTIFICATION_MIN } from "../lib/format";
import { useAsync } from "../lib/useAsync";

export function RequestFormPage() {
  const resourceId = Number(useParams().resourceId);
  const navigate = useNavigate();
  const fieldId = useId();
  const hintId = useId();
  const resources = useAsync(() => api.resources(), []);
  const resource = resources.data?.find((r) => r.id === resourceId);

  const [justification, setJustification] = useState("");
  const [touched, setTouched] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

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
    if (problem || !resource) return;
    setSubmitting(true);
    setError(null);
    try {
      const created = await api.createRequest(resource.id, justification.trim());
      navigate(`/requests/${created.id}`, { state: { flash: "Request submitted." } });
    } catch (err) {
      setError(err as ApiError);
      setSubmitting(false);
    }
  }

  if (resources.loading) return <Loading what="the resource" />;
  if (resources.error) return <ErrorNotice error={resources.error} onRetry={resources.reload} />;
  if (!resource) {
    return (
      <div className="notice notice--warn">
        This resource is not in the catalog (it may have been retired). <Link to="/">Back to the catalog</Link>
      </div>
    );
  }

  return (
    <>
      <PageHeader kicker="New request" title={resource.name} />
      <div className="split">
        <section className="panel" aria-labelledby="about-resource">
          <h2 id="about-resource" className="panel__title">
            About this {resource.type === "app" ? "app" : "group"}
          </h2>
          <p>
            <TypeTag type={resource.type} />
          </p>
          <p>{resource.description || "No description."}</p>
          <p className="muted small">
            On approval, the system {resource.type === "app" ? "assigns you to this app" : "adds you to this group"}{" "}
            in Okta automatically.
          </p>
        </section>

        <form className="panel form" onSubmit={submit} noValidate>
          <label htmlFor={fieldId} className="field-label">
            Why do you need it?
          </label>
          <p id={hintId} className="field-hint">
            The approver reads this. Name the task, project or ticket. {JUSTIFICATION_MIN} to{" "}
            {JUSTIFICATION_MAX} characters.
          </p>
          <textarea
            id={fieldId}
            rows={6}
            value={justification}
            onChange={(e) => setJustification(e.target.value)}
            onBlur={() => setTouched(true)}
            aria-describedby={hintId}
            aria-invalid={touched && problem ? true : undefined}
            maxLength={JUSTIFICATION_MAX + 200}
          />
          <div className="field-foot">
            <span className={touched && problem ? "field-error" : "muted"} aria-live="polite">
              {touched && problem ? problem : " "}
            </span>
            <span className="counter">
              {length}/{JUSTIFICATION_MAX}
            </span>
          </div>
          {error && <ErrorNotice error={error} />}
          {error?.code === "duplicate_open_request" && (
            <p className="small">
              <Link to="/requests">See your requests</Link>
            </p>
          )}
          <div className="form__actions">
            <Link to="/" className="button button--ghost">
              Cancel
            </Link>
            <button type="submit" className="button" disabled={submitting}>
              {submitting ? "Submitting..." : "Submit request"}
            </button>
          </div>
        </form>
      </div>
    </>
  );
}
