/** [3] or [3][4] → links the renderer turns into citation chips; [q1-e2, q1-e3] likewise while streaming. */
export function linkCitations(markdown: string): string {
  const [body, refs] = markdown.split(/\n## References\n/);
  const linked = body
    .replace(/\[(\d+)\](?!\()/g, "[$1](#cite-$1)")
    .replace(/\[((?:q\d+-e\d+)(?:,\s*q\d+-e\d+)*)\](?!\()/g, (_, ids: string) =>
      ids.split(/,\s*/).map((id) => `[${id}](#ev-${id})`).join(""));
  return refs === undefined ? linked : `${linked}\n## References\n${refs}`;
}
