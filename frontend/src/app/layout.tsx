import type { Metadata } from "next";
import { Plus_Jakarta_Sans } from "next/font/google";
import "./globals.css";

const jakarta = Plus_Jakarta_Sans({
  subsets: ["latin"],
  variable: "--font-jakarta",
  weight: ["400", "500", "600", "700", "800"],
});

export const metadata: Metadata = {
  title: "UniConvert Studio — Universal File, Photo & PDF Converter",
  description:
    "Convert PDF to Word, Word to PDF, photos, spreadsheets, and media securely with zero permanent storage.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={`${jakarta.variable} dark`}>
      <body className="font-sans antialiased bg-slate-50 text-slate-900 dark:bg-[#070b16] dark:text-slate-100 transition-colors">
        {children}
      </body>
    </html>
  );
}
