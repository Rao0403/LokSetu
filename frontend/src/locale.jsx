import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { messages } from "./localeMessages.js";

export const locales = { en: "English", hi: "हिन्दी", mr: "मराठी", kn: "ಕನ್ನಡ" };
export const regional = { en: "en-IN", hi: "hi-IN", mr: "mr-IN", kn: "kn-IN" };
const LocaleContext = createContext({ locale: "en", t: (value) => value });

export function LocaleProvider({ children }) {
  const [locale, setLocale] = useState(() => {
    const saved = window.localStorage.getItem("loksetu-language");
    return Object.hasOwn(locales, saved) ? saved : "en";
  });
  useEffect(() => {
    document.documentElement.lang = locale;
    window.localStorage.setItem("loksetu-language", locale);
  }, [locale]);
  const translate = useCallback((text, values = {}) => {
    if (typeof text !== "string") return text;
    const label = (locale !== "en" && messages[text]?.[locale]) || text;
    return label.replace(/\{(\w+)\}/g, (match, name) => values[name] ?? match);
  }, [locale]);
  // A stable context value stops every useLocale() consumer re-rendering on unrelated parent renders.
  const value = useMemo(() => ({ locale, setLocale, t: translate }), [locale, translate]);
  return <LocaleContext.Provider value={value}>{children}</LocaleContext.Provider>;
}

export function useLocale() { return useContext(LocaleContext); }
