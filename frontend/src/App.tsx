import { BrowserRouter, Link, Route, Routes } from "react-router-dom";

import { SessionProvider, useSession } from "./auth/session";
import { Layout } from "./components/Layout";
import { Empty, ErrorNotice, Loading } from "./components/ui";
import { CatalogPage } from "./pages/CatalogPage";
import { ChooseUserPage } from "./pages/ChooseUserPage";
import { InboxPage } from "./pages/InboxPage";
import { MyRequestsPage } from "./pages/MyRequestsPage";
import { RequestDetailPage } from "./pages/RequestDetailPage";
import { RequestFormPage } from "./pages/RequestFormPage";

export function App() {
  return (
    <SessionProvider>
      <BrowserRouter>
        <Gate />
      </BrowserRouter>
    </SessionProvider>
  );
}

/** Nothing but the identity picker until we know who the user is. */
function Gate() {
  const { userId, me } = useSession();
  if (userId === null) return <ChooseUserPage />;
  // While switching identity, do not render screens for the previous user.
  if (me.loading && (!me.data || me.data.id !== userId)) return <Loading what="your profile" />;
  if (me.error) {
    if (me.error.status === 401) {
      return <ChooseUserPage problem="That user no longer exists. Pick someone else." />;
    }
    return (
      <main className="page page--narrow">
        <ErrorNotice error={me.error} onRetry={me.reload} />
      </main>
    );
  }
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<CatalogPage />} />
        <Route path="catalog/:resourceId/request" element={<RequestFormPage />} />
        <Route path="requests" element={<MyRequestsPage />} />
        <Route path="requests/:requestId" element={<RequestDetailPage />} />
        <Route path="inbox" element={<InboxPage />} />
        <Route
          path="*"
          element={
            <Empty title="This page does not exist.">
              <Link to="/">Go to the catalog</Link>
            </Empty>
          }
        />
      </Route>
    </Routes>
  );
}
