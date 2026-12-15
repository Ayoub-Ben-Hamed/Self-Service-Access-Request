import type { AuditEvent } from "../api/types";
import { describeEvent, formatDate } from "../lib/format";

const day = new Intl.DateTimeFormat(undefined, { weekday: "short", day: "numeric", month: "short" });
const clock = new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });

/** The audit trail as a timetable: exact times in one column, oldest first, grouped by day. */
export function Timetable({ events }: { events: AuditEvent[] }) {
  const groups: { label: string; events: AuditEvent[] }[] = [];
  for (const event of events) {
    const label = day.format(new Date(event.created_at));
    const last = groups[groups.length - 1];
    if (last && last.label === label) last.events.push(event);
    else groups.push({ label, events: [event] });
  }

  if (events.length === 0) return <p className="muted">No events recorded yet.</p>;

  return (
    <div className="timetable">
      {groups.map((group) => (
        <section key={group.label} className="timetable__day" aria-label={group.label}>
          <h3 className="timetable__date">{group.label}</h3>
          <ol className="timetable__rows">
            {group.events.map((event) => {
              const view = describeEvent(event);
              return (
                <li key={event.id} className={`timetable__row tone--${view.tone}`}>
                  <time className="timetable__time" dateTime={event.created_at} title={formatDate(event.created_at)}>
                    {clock.format(new Date(event.created_at))}
                  </time>
                  <span className="timetable__dot" aria-hidden="true" />
                  <div className="timetable__what">
                    <p className="timetable__title">{view.title}</p>
                    {view.body && <p className="timetable__body">{view.body}</p>}
                    <code className="timetable__code">{event.event_type}</code>
                  </div>
                </li>
              );
            })}
          </ol>
        </section>
      ))}
    </div>
  );
}
