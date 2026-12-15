import type { AccessRequest } from "../api/types";
import { useMe } from "../auth/session";
import { formatDate, timeAgo } from "../lib/format";
import { routeFor, SIGNAL, whereNow, type StationState } from "../lib/route";
import { Icon, type IconName } from "./Icon";

const GLYPH: Partial<Record<StationState, IconName>> = {
  done: "check",
  terminus: "check",
  error: "x",
  stop: "ban",
};

const SPOKEN: Record<StationState, string> = {
  done: "passed",
  current: "current stop",
  error: "failed here",
  stop: "line ends here",
  terminus: "arrived",
  skipped: "not served",
  upcoming: "not reached yet",
};

/** The request's lifecycle as a route line with four stations. */
export function RouteLine({ request }: { request: AccessRequest }) {
  const me = useMe();
  const signal = SIGNAL[request.status];
  return (
    <ol className={`route route--${signal}`} aria-label="Where this request is">
      {routeFor(request, me.id).map((station) => {
        const glyph = GLYPH[station.state];
        return (
          <li key={station.key} className="route__stop" data-state={station.state} data-arrival={station.arrival ?? undefined}>
            <span className="route__track" aria-hidden="true">
              <span className="route__seg" />
              <span className="route__dot">{glyph && <Icon name={glyph} size={13} strokeWidth={3} />}</span>
            </span>
            <span className="route__name">{station.name}</span>
            <span className="route__detail">{station.detail}</span>
            {station.at && (
              <time className="route__time" dateTime={station.at} title={formatDate(station.at)}>
                {timeAgo(station.at)}
              </time>
            )}
            <span className="visually-hidden">({SPOKEN[station.state]})</span>
          </li>
        );
      })}
    </ol>
  );
}

/** The same route at list size: four dots, three segments, and where the request is now. */
export function MiniRoute({ request, label = true }: { request: AccessRequest; label?: boolean }) {
  const me = useMe();
  const stations = routeFor(request, me.id);
  const now = whereNow(request, me.id);
  return (
    <span className={`mini-route mini-route--${SIGNAL[request.status]}`}>
      <span className="mini-route__line" role="img" aria-label={now}>
        {stations.map((s) => (
          <span key={s.key} className="mini-route__stop" data-state={s.state} data-arrival={s.arrival ?? undefined}>
            <span className="mini-route__seg" />
            <span className="mini-route__dot" />
          </span>
        ))}
      </span>
      {label && (
        <span className="mini-route__label" aria-hidden="true">
          {now}
        </span>
      )}
    </span>
  );
}

const MAP: { name: string; text: string; branch?: string }[] = [
  { name: "Requested", text: "The employee picks an app or group and writes why." },
  {
    name: "Review",
    text: "The assigned approver decides. Nobody decides on their own request.",
    branch: "Denied: the line ends, with a note",
  },
  {
    name: "Okta",
    text: "The backend calls the Okta API, with bounded retries.",
    branch: "Failed: the approver can retry",
  },
  { name: "Granted", text: "Access is active. Every step is in the audit trail." },
];

/** How every request travels, drawn once as a line map. Explanatory, not live data. */
export function LineMap({ tone = "light" }: { tone?: "light" | "dark" }) {
  return (
    <ol className={`line-map line-map--${tone}`} aria-label="How a request travels">
      {MAP.map((stop, i) => (
        <li key={stop.name} className="line-map__stop">
          <span className="line-map__track" aria-hidden="true">
            <span className="line-map__seg" data-first={i === 0 || undefined} />
            <span className="line-map__dot" data-last={i === MAP.length - 1 || undefined} />
          </span>
          <span className="line-map__name">{stop.name}</span>
          <span className="line-map__text">{stop.text}</span>
          {stop.branch && <span className="line-map__branch">{stop.branch}</span>}
        </li>
      ))}
    </ol>
  );
}
