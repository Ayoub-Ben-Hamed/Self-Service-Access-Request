import { BrowserRouter, Link, Route, Routes } from "react-router-dom";

import { SessionProvider, useSession } from "./auth/session";
import { Layout } from "./components/Layout";
import { ToastProvider } from "./components/Toast";
import { EmptyState, ErrorNotice, Spinner } from "./components/ui";
import { CatalogPage } from "./pages/CatalogPage";
import { ChooseUserPage } from "./pages/ChooseUserPage";
import { InboxPage } from "./pages/InboxPage";
import { MyRequestsPage } from "./pages/MyRequestsPage";
import { OverviewPage } from "./pages/OverviewPage";
import { RequestDetailPage } from "./pages/RequestDetailPage";

export function App() {
  return (
    <SessionProvider>
      <ToastProvider>
        <BrowserRouter>
          <Gate />
        </BrowserRouter>
      </ToastProvider>
    </SessionProvider>
  );
}

/** Nothing but the identity picker until we know who the user is. */
function Gate() {
  const { userId, me } = useSession();
  if (userId === null) return <ChooseUserPage />;
  // While switching identity, do not render screens for the previous user.
  if (me.loading && (!me.data || me.data.id !== userId)) {
    return (
      <div className="center-screen">
        <Spinner label="Loading your profile" />
      </div>
    );
  }
  if (me.error) {
    if (me.error.status === 401) {
      return <ChooseUserPage problem="That user no longer exists. Pick someone else." />;
    }
    return (
      <main className="center-screen">
        <ErrorNotice error={me.error} onRetry={me.reload} />
      </main>
    );
  }
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<OverviewPage />} />
        <Route path="catalog" element={<CatalogPage />} />
        <Route path="catalog/:resourceId/request" element={<CatalogPage />} />
        <Route path="requests" element={<MyRequestsPage />} />
        <Route path="requests/:requestId" element={<RequestDetailPage />} />
        <Route path="inbox" element={<InboxPage />} />
        <Route
          path="*"
          element={
            <EmptyState icon="info" title="This page does not exist" action={<Link to="/" className="btn btn--primary">Go to overview</Link>} />
          }
        />
      </Route>
    </Routes>
  );
}
