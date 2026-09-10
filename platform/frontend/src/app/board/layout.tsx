import type { Metadata, Viewport } from "next";

export const metadata: Metadata = {
  title: "Bãi đỗ xe · Smart Parking",
  description: "Số chỗ còn trống · Available parking spaces",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  maximumScale: 1,
  userScalable: false,
  themeColor: "#0A0E14",
};

/**
 * The board is always dark and never inherits the admin chrome (doc 06 s8.2).
 * It is a separate route group precisely so a change to the dashboard shell
 * cannot alter what the sign at the entrance displays.
 */
export default function BoardLayout({ children }: { children: React.ReactNode }) {
  return <div className="dark">{children}</div>;
}
