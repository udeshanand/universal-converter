import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "UniConvert Studio — File, Photo & PDF Converter",
  description:
    "Convert images and PDFs locally in your browser, or process documents, spreadsheets, and media through temporary, auto-cleaned server workspaces.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="font-sans antialiased bg-slate-50 text-slate-900 dark:bg-[#0b1120] dark:text-slate-100 transition-colors">
        {children}
      </body>
    </html>
  );
}
