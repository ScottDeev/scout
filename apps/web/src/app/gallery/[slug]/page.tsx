import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { GalleryReplay } from "@/components/activity/replay-player";
import { Backdrop } from "@/components/site/backdrop";
import { Footer, Nav } from "@/components/site/nav";
import { GALLERY, galleryRun } from "@/gallery";

export function generateStaticParams() {
  return GALLERY.map((r) => ({ slug: r.slug }));
}

export async function generateMetadata({ params }: PageProps<"/gallery/[slug]">): Promise<Metadata> {
  const run = galleryRun((await params).slug);
  return { title: run ? run.title : "Replay", description: run?.objective };
}

export default async function GalleryPage({ params }: PageProps<"/gallery/[slug]">) {
  const run = galleryRun((await params).slug);
  if (!run) notFound();
  return (
    <>
      <Backdrop />
      <Nav />
      <main className="mx-auto w-full max-w-7xl flex-1 px-5 pt-8">
        <Link href="/#gallery" className="font-mono text-[12px] text-mist-400 hover:text-mist-100">← gallery</Link>
        <div className="mt-4"><GalleryReplay run={run} /></div>
      </main>
      <Footer />
    </>
  );
}
