/** Grid and slow-drifting light behind the page. Pure CSS: no JavaScript, stops with reduced motion. */
export function Backdrop() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
      <div className="bg-grid absolute inset-0" />
      <div className="absolute -top-40 left-1/2 h-[560px] w-[900px] -translate-x-1/2 animate-drift rounded-full bg-[radial-gradient(closest-side,rgba(94,234,212,0.14),transparent)] blur-2xl" />
      <div className="absolute top-40 -right-40 h-[480px] w-[620px] animate-drift rounded-full bg-[radial-gradient(closest-side,rgba(167,139,250,0.10),transparent)] blur-2xl [animation-delay:-8s]" />
    </div>
  );
}
