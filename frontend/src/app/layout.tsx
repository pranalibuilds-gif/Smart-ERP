import type { Metadata } from "next";
import "./globals.css";
import { ClientApp } from "@/components/ClientApp";

export const metadata: Metadata = {
  title: "SmartERP | Business workspace",
  description: "Accounting, inventory, and reporting in one workspace.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body>
        <ClientApp>{children}</ClientApp>
      </body>
    </html>
  );
}
