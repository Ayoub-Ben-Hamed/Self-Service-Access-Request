import type { AuditEvent } from "../api/types";
import { describeEvent, formatDate, timeAgo } from "../lib/format";
import { Icon } from "./Icon";

/** The request's history, built from its audit events, oldest first. */
export function Timeline({ events }: { events: AuditEvent[] }) {
  return (
    <ol className="timeline">
      {events.map((event) => {
        const view = describeEvent(event);
        return (
          <li key={event.id} className="timeline__item">
            <span className={`timeline__icon tone--${view.tone}`}>
              <Icon name={view.icon} size={14} />
            </span>
            <div className="timeline__content">
              <p className="timeline__title">{view.title}</p>
              {view.body && <p className="timeline__body">{view.body}</p>}
              <p className="timeline__meta">
                <time dateTime={event.created_at} title={formatDate(event.created_at)}>
                  {timeAgo(event.created_at)}
                </time>
                <span aria-hidden="true"> · </span>
                <code>{event.event_type}</code>
              </p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
