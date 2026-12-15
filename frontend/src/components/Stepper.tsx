import type { AccessRequest } from "../api/types";
import { timeAgo } from "../lib/format";
import { Icon, type IconName } from "./Icon";

type StepState = "done" | "current" | "error" | "skipped" | "upcoming";

interface Step {
  title: string;
  detail: string;
  state: StepState;
  icon: IconName;
}

/** The lifecycle as three steps: requested, reviewed, provisioned in Okta. */
export function LifecycleStepper({ request }: { request: AccessRequest }) {
  const approver = request.approver?.display_name ?? "the approver";
  const s = request.status;

  const steps: Step[] = [
    { title: "Requested", detail: timeAgo(request.requested_at), state: "done", icon: "send" },
    s === "pending"
      ? { title: "Review", detail: `Waiting for ${approver}`, state: "current", icon: "clock" }
      : s === "denied"
        ? { title: "Denied", detail: timeAgo(request.decided_at), state: "error", icon: "ban" }
        : { title: "Approved", detail: timeAgo(request.decided_at), state: "done", icon: "check" },
    s === "provisioned"
      ? { title: "Granted in Okta", detail: timeAgo(request.provisioned_at), state: "done", icon: "shield" }
      : s === "provisioning"
        ? { title: "Granting in Okta", detail: "In progress", state: "current", icon: "spinner" }
        : s === "failed"
          ? { title: "Okta failed", detail: "Can be retried", state: "error", icon: "alert" }
          : s === "denied"
            ? { title: "Okta", detail: "Not needed", state: "skipped", icon: "shield" }
            : { title: "Okta", detail: "After approval", state: "upcoming", icon: "shield" },
  ];

  return (
    <ol className="stepper" aria-label="Progress">
      {steps.map((step, i) => (
        <li key={i} className={`stepper__step stepper__step--${step.state}`}>
          <span className="stepper__dot">
            <Icon
              name={step.state === "done" ? "check" : step.icon}
              size={15}
              className={step.icon === "spinner" ? "spin" : undefined}
            />
          </span>
          <span className="stepper__text">
            <span className="stepper__title">{step.title}</span>
            <span className="stepper__detail">{step.detail}</span>
          </span>
          <span className="visually-hidden">({step.state})</span>
        </li>
      ))}
    </ol>
  );
}
