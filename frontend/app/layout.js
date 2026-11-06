import "./globals.css";

export const metadata = {
  title: "YouTube Clipper",
  description: "AI YouTube Clip Generator",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
