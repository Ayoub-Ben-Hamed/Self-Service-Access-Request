import { Link } from "react-router-dom";

import { api } from "../api/client";
import { useMe } from "../auth/session";
import { RequestList } from "../components/RequestList";
import { Empty, ErrorNotice, Loading, PageHeader, RefreshButton } from "../components/ui";
import { useAsync } from "../lib/useAsync";

export function MyRequestsPage() {
  const me = useMe();
  const requests = useAsync(() => api.listRequests({ requester_id: me.id }), [me.id]);

  return (
    <>
      <PageHeader
        kicker="My requests"
        title="Your access requests"
        actions={<RefreshButton onClick={requests.reload} busy={requests.loading} />}
      />
      {requests.loading && !requests.data && <Loading what="your requests" />}
      {requests.error && <ErrorNotice error={requests.error} onRetry={requests.reload} />}
      {requests.data?.length === 0 && (
        <Empty title="You have not requested anything yet.">
          <Link to="/">Browse the catalog</Link> to ask for an app or a group.
        </Empty>
      )}
      {requests.data && requests.data.length > 0 && (
        <RequestList requests={requests.data} perspective="requester" />
      )}
    </>
  );
}
