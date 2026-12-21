import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "StoryVerse AI — Interactive Storytelling Engine",
  description:
    "Multi-character AI storytelling and roleplay platform with tiered memory and state versioning.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-obsidian text-slate-100 antialiased">
        {children}
      </body>
    </html>
  );
}
