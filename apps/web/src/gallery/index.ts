import type { GalleryRun } from "@/lib/events";
import tbScreeningStandard from "./tb-screening-standard.json";
import tbAiXray from "./tb-ai-xray.json";

/** Curated runs, exported from real runs by services/agent/scripts/export_gallery.py. */
export const GALLERY = [tbAiXray, tbScreeningStandard] as unknown as GalleryRun[];

export function galleryRun(slug: string): GalleryRun | undefined {
  return GALLERY.find((r) => r.slug === slug);
}
