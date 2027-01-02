import { Backdrop } from "./backdrop";
import { Footer, Nav } from "./nav";

/** The frame every inner page shares: background, nav, a centred column, footer. */
export function Shell({ children, width = "max-w-7xl" }: { children: React.ReactNode; width?: string }) {
  return (
    <>
      <Backdrop />
      <Nav />
      <main className={`mx-auto w-full ${width} flex-1 px-5 pt-8`}>{children}</main>
      <Footer />
    </>
  );
}
