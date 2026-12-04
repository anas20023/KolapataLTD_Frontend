import type { Metadata } from "next";
import "./globals.css";

const title = "One App | Next.js starter";
const description = "A Next.js starter with the App Router, React, and Tailwind CSS. Learn how to run and edit it locally.";

export const metadata: Metadata = {
  title,
  description,
  openGraph: { title, description, type: "website" },
  other: { "page-type": "software", "site-kind": "software" },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" data-type="software" className="h-full antialiased">
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
