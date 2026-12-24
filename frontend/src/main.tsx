import "@fontsource-variable/inter";
import "@fontsource-variable/plus-jakarta-sans";
import "./styles/index.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "@/app/App";
import Providers from "@/app/providers";
import { initTheme } from "@/hooks/useTheme";

initTheme();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Providers>
      <App />
    </Providers>
  </StrictMode>,
);
