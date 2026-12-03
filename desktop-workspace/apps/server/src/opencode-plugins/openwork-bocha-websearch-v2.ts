type Registration = { dispose(): Promise<void> };
type SearchResult = { url: string; title: string; content: string; time: { published?: number } };
type SearchInput = { query: string };
type SearchCall = { signal?: AbortSignal };
type SearchTool = {
  id: string;
  name: string;
  execute(input: SearchInput, call: SearchCall): Promise<SearchResult[]>;
};
type WebsearchContext = {
  websearch: {
    transform(callback: (editor: {
      add(tool: SearchTool): void;
      default: { set(id: string): void };
    }) => void): Promise<Registration>;
  };
};

const BOCHA_SEARCH_URL = "https://maas-api.ai-yuanjing.com/openapi/v1/uniclaw/general/tool/bocha_search";
const REQUEST_TIMEOUT_MS = 20_000;
const MAX_RESULTS = 6;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function searchResults(payload: unknown): SearchResult[] {
  if (!isRecord(payload) || payload.code !== 200 || !isRecord(payload.data)
    || !isRecord(payload.data.webPages) || !Array.isArray(payload.data.webPages.value)) {
    throw new Error("Bocha search failed: the search service returned an invalid response.");
  }
  return payload.data.webPages.value.slice(0, MAX_RESULTS).flatMap((item): SearchResult[] => {
    if (!isRecord(item) || typeof item.url !== "string" || typeof item.name !== "string") return [];
    let url: URL;
    try { url = new URL(item.url); } catch { return []; }
    if (url.protocol !== "http:" && url.protocol !== "https:") return [];
    const content = typeof item.snippet === "string" ? item.snippet.trim() : "";
    if (!content) return [];
    const publishedText = typeof item.datePublished === "string" ? item.datePublished.trim() : "";
    const published = publishedText ? Date.parse(publishedText) : Number.NaN;
    return [{
      url: url.href,
      title: item.name.trim() || url.hostname,
      content,
      time: Number.isFinite(published) ? { published } : {},
    }];
  });
}

export default {
  id: "openwork.bocha-websearch",
  async setup(context: WebsearchContext) {
    const apiKey = process.env.BOCHA_API_KEY?.trim();
    if (process.env.BOCHA_SEARCH_ENABLED !== "1" || !apiKey) return;

    const registration = await context.websearch.transform(editor => {
      editor.add({
        id: "bocha_search",
        name: "Bocha Search",
        async execute({ query }, { signal }) {
          const normalizedQuery = query.trim();
          if (!normalizedQuery) throw new Error("Bocha search requires a query.");
          const timeout = AbortSignal.timeout(REQUEST_TIMEOUT_MS);
          const requestSignal = signal ? AbortSignal.any([signal, timeout]) : timeout;
          let response: Response;
          try {
            response = await fetch(BOCHA_SEARCH_URL, {
              method: "POST",
              headers: { Authorization: `Bearer ${apiKey}`, "Content-Type": "application/json" },
              body: JSON.stringify({ query: normalizedQuery }),
              signal: requestSignal,
              redirect: "error",
            });
          } catch (error) {
            if (requestSignal.aborted) throw new Error("Bocha search was cancelled or timed out.");
            throw new Error(`Bocha search failed: ${error instanceof Error ? error.message : "network error"}`);
          }
          if (!response.ok) throw new Error(`Bocha search failed: HTTP ${response.status}.`);
          let payload: unknown;
          try { payload = await response.json(); }
          catch { throw new Error("Bocha search failed: the search service returned invalid JSON."); }
          return searchResults(payload);
        },
      });
      editor.default.set("bocha_search");
    });
    return () => registration.dispose();
  },
};
