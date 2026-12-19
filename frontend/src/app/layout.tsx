import type { Metadata } from "next";
import "./globals.css";
import { Providers } from "@/components/providers";

export const metadata: Metadata = {
  title: "RamAIn Growth Engine — B2B Customer Acquisition Platform",
  description:
    "Discover high-fit operations teams, uncover repetitive UI workflow signals, qualify leads, and manage RamAIn B2B outreach.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
