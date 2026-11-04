import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = {
  title: "RIPPLE — Every event leaves a blueprint.",
  description:
    "Source-backed procurement preflight, workflow orchestration, and institutional memory.",
};
export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
