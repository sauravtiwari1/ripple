import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
// Geist (Vercel's open-source typeface) and Radix Colors scales: light for the white page,
// dark gray and amber for the black sections (header, event band, demo bar, toasts).
import "@fontsource-variable/geist";
// Bitter: an open slab serif close to the Adelle headings on usm.edu.
import "@fontsource-variable/bitter";
import "@radix-ui/colors/gray.css";
import "@radix-ui/colors/gray-alpha.css";
import "@radix-ui/colors/amber.css";
import "@radix-ui/colors/amber-alpha.css";
import "@radix-ui/colors/red.css";
import "@radix-ui/colors/red-alpha.css";
import "@radix-ui/colors/blue.css";
import "@radix-ui/colors/blue-alpha.css";
import "@radix-ui/colors/green.css";
import "@radix-ui/colors/green-alpha.css";
import "@radix-ui/colors/gray-dark.css";
import "@radix-ui/colors/gray-dark-alpha.css";
import "@radix-ui/colors/amber-dark.css";
import "@radix-ui/colors/amber-dark-alpha.css";
import "./app/globals.css";
import Home from "./app/page";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Home />
  </StrictMode>,
);
