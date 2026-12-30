import { Link, Route, Routes } from "react-router-dom";

import { AppLayout } from "./components/AppLayout";
import { EmptyState } from "./components/States";
import { EvalsPage } from "./features/evals/EvalsPage";
import { PlaygroundPage } from "./features/playground/PlaygroundPage";
import { TracesPage } from "./features/traces/TracesPage";

function NotFound() {
  return (
    <EmptyState title="Page not found">
      <Link className="link" to="/">
        Back to the playground
      </Link>
    </EmptyState>
  );
}

export function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<PlaygroundPage />} />
        <Route path="evals" element={<EvalsPage />} />
        <Route path="traces" element={<TracesPage />} />
        <Route path="traces/:traceId" element={<TracesPage />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
