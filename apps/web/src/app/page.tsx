import { Backdrop } from "@/components/site/backdrop";
import { Engineering, GalleryCards, Hero, HowItWorks, Proof } from "@/components/site/landing";
import { Footer, Nav } from "@/components/site/nav";
import { GALLERY } from "@/gallery";

export default function Home() {
  return (
    <>
      <Backdrop />
      <Nav />
      <main className="flex-1">
        <Hero run={GALLERY[0]} />
        <Proof />
        <HowItWorks />
        <GalleryCards runs={GALLERY} />
        <Engineering />
      </main>
      <Footer />
    </>
  );
}
