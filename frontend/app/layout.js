import "./globals.css";

export const metadata = {
  title: "MenoClipper",
  description:
    "Local video clipping studio for macOS: podcast clips, screen recordings, and football highlights as 9:16 with captions.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
