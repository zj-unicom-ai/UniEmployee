const ACCEPT_LANGUAGE_BY_LOCALE = Object.freeze({
  en: "en-US,en;q=0.9",
  ja: "ja-JP,ja;q=0.9,en;q=0.8",
  zh: "zh-CN,zh;q=0.9,en;q=0.8",
  vi: "vi-VN,vi;q=0.9,en;q=0.8",
  "pt-BR": "pt-BR,pt;q=0.9,en;q=0.8",
  th: "th-TH,th;q=0.9,en;q=0.8",
  fr: "fr-FR,fr;q=0.9,en;q=0.8",
  ca: "ca-ES,ca;q=0.9,es;q=0.8,en;q=0.7",
  es: "es-ES,es;q=0.9,en;q=0.8",
  ru: "ru-RU,ru;q=0.9,en;q=0.8",
  it: "it-IT,it;q=0.9,en;q=0.8",
});
const BROWSER_PAGE_URLS = ["http://*/*", "https://*/*"];

/** @param {string} locale */
export function browserAcceptLanguage(locale) {
  return Object.hasOwn(ACCEPT_LANGUAGE_BY_LOCALE, locale) ? ACCEPT_LANGUAGE_BY_LOCALE[locale] : null;
}

/**
 * Keep the built-in browser's request language aligned with the app preference.
 * @param {{ onBeforeSendHeaders: (filter: { urls: string[] }, listener: (details: { requestHeaders?: Record<string, string> }, callback: (result: { requestHeaders: Record<string, string> }) => void) => void) => void }} webRequest
 */
export function installBrowserAcceptLanguage(webRequest) {
  let acceptLanguage = browserAcceptLanguage("zh");
  webRequest.onBeforeSendHeaders({ urls: BROWSER_PAGE_URLS }, (details, callback) => {
    const requestHeaders = Object.fromEntries(
      Object.entries(details.requestHeaders ?? {}).filter(([name]) => name.toLowerCase() !== "accept-language"),
    );
    requestHeaders["Accept-Language"] = acceptLanguage;
    callback({ requestHeaders });
  });

  return (locale) => {
    const next = browserAcceptLanguage(locale);
    if (!next) return false;
    acceptLanguage = next;
    return true;
  };
}
