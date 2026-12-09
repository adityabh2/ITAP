/** App-wide providers: server-state cache, router, auth session and toasts. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { BrowserRouter } from "react-router-dom";
import { Toaster } from "sonner";
import { AuthProvider } from "@/contexts/AuthContext";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Client errors (4xx) are final; retry once for network/5xx.
      retry: (n, e: any) => n < 1 && !(e?.status >= 400 && e?.status < 500),
      refetchOnWindowFocus: false,
      staleTime: 15_000,
    },
  },
});

export default function Providers({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthProvider>
          {children}
          <Toaster position="top-right" richColors closeButton visibleToasts={4} toastOptions={{ className: "!rounded-xl !shadow-raised !font-sans", duration: 4500 }} />
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
