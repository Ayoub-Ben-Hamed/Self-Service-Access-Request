import type { AuditEvent } from "../api/types";
import { describeEvent, formatDate } from "../lib/format";

/** The request's history, built from its audit events, oldest first. */
export function Timeline({ events }: { events: AuditEvent[] }) {
  return (
    <ol className="timeline">
      {events.map((event) => {
        const { title, body } = describeEvent(event);
        return (
          <li key={event.id} className={`timeline__item timeline__item--${event.event_type.split(".")[0]}`}>
            <time className="timeline__time" dateTime={event.created_at}>
              {formatDate(event.created_at)}
            </time>
            <div>
              <p className="timeline__title">{title}</p>
              {body && <p className="timeline__body">{body}</p>}
              <p className="timeline__meta">
                <code>{event.event_type}</code>
              </p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
