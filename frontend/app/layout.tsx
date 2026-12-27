import type { Metadata } from "next";
import { AppProviders } from "@/lib/providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "TandyrOpt — HAN-NAN Wholesale Bakery",
  description: "Wholesale Bakery Management System (RU / KK)",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ru">
      <body className="antialiased selection:bg-amberbrand-500/20">
        <AppProviders>{children}</AppProviders>
      </body>
    </html>
  );
}
