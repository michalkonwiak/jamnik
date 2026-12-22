import { Recovery } from "./ui/Recovery";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { applySavedTheme } from "./app/theme";
import "./styles.css";

const client = new QueryClient({
  defaultOptions: {
    // Core is local: a failed call is a real answer, not a flaky network.
    queries: { retry: false, refetchOnWindowFocus: true },
    mutations: { retry: false },
  },
});

applySavedTheme();

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root");

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <Recovery>
        <App />
      </Recovery>
    </QueryClientProvider>
  </StrictMode>,
);
