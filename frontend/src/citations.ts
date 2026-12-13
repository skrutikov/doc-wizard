import type { Source } from "./stream";

function escapeMarkdown(text: string): string {
  return text.replace(/[\r\n]/g, " ").replace(/[\\`*_[\]<>]/g, "\\$&");
}

function officialPdfLink(source: Source): string | null {
  if (!source.url) return null;
  try {
    const url = new URL(source.url);
    // Only the curated official corpus supplies public PDF URLs.
    if (url.protocol !== "https:" || url.hostname !== "nvlpubs.nist.gov" ||
        url.username || url.password || url.port || !url.pathname.endsWith(".pdf")) return null;
    url.hash = "page=" + source.page;
    return url.href;
  } catch {
    return null;
  }
}

export function formatSources(sources: Source[]): string {
  if (!sources.length) return "";
  const rows = sources.map(source => {
    const title = escapeMarkdown(source.title) + (source.year ? " (" + source.year + ")" : "");
    const link = officialPdfLink(source);
    const label = link ? "[" + title + "](<" + link + ">)" : title;
    return "- **" + source.citation + "** · " + label +
      " · PDF page " + source.page + " · cosine " + source.score.toFixed(3);
  });
  return "**Retrieved sources**\n\n" + rows.join("\n") +
    "\n\n*Retrieval scores are similarity values, not answer confidence.*";
}
