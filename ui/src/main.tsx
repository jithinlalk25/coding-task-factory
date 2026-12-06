import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Navigate, RouterProvider, useParams } from "react-router-dom";
import { Layout } from "./components/Layout";
import { GraderPage } from "./pages/Grader";
import { HowItWorksPage } from "./pages/HowItWorks";
import { NotFoundPage } from "./pages/NotFound";
import { OverviewPage } from "./pages/Overview";
import { NewRunPage } from "./pages/NewRun";
import { RunPage } from "./pages/Run";
import { RepoPage } from "./pages/Repo";
import { RunsPage } from "./pages/Runs";
import { SetupPage } from "./pages/Setup";
import { TaskPage } from "./pages/Task";
import { TasksPage } from "./pages/Tasks";
import { VariationPage } from "./pages/Variation";
import "./styles.css";

// Keyed by id: going from one run or task straight to another starts with clean state, never the old page's data.
function RunRoute() {
  const { runId = "" } = useParams();
  return <RunPage key={runId} />;
}
function TaskRoute() {
  const { source = "", taskId = "" } = useParams();
  return <TaskPage key={`${source}/${taskId}`} />;
}

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: "/", element: <OverviewPage /> },
      { path: "/how-it-works", element: <HowItWorksPage /> },
      { path: "/runs", element: <RunsPage /> },
      { path: "/runs/new", element: <NewRunPage /> },
      { path: "/runs/:runId", element: <RunRoute /> },
      { path: "/tasks", element: <TasksPage /> },
      { path: "/tasks/:source/:taskId", element: <TaskRoute /> },
      { path: "/variation", element: <VariationPage /> },
      { path: "/repo", element: <RepoPage /> },
      { path: "/grader", element: <GraderPage /> },
      { path: "/environment", element: <SetupPage /> },
      { path: "/setup", element: <Navigate to="/environment" replace /> }, // the page's old address
      { path: "*", element: <NotFoundPage /> },
    ],
  },
], { future: { v7_relativeSplatPath: true } });

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <RouterProvider router={router} future={{ v7_startTransition: true }} />
  </StrictMode>,
);
