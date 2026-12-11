import type { Metadata } from "next";
import "./globals.css";
import { AuthProvider } from "@/components/AuthContext";

export const metadata: Metadata = {
  title: "AI CLIP STUDIO — Video Clipping & Management Platform",
  description:
    "AI-powered sequential YouTube & authorized video clipping, branding, permanent clip library, and publishing manager.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="bg-[#0B1020] text-[#F8FAFC] antialiased">
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
