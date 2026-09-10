import type { Metadata } from "next";

import "./globals.css";
import { Providers } from "@/components/providers";

export const metadata: Metadata = {
  title: "Smart Parking Lot",
  description:
    "Self-hosted IoT platform for the HCMUT smart parking-lot pilot: live slot monitoring, entry/exit sessions and the camera-versus-ultrasonic comparison study.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="vi" suppressHydrationWarning>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
