import { createContext, useContext, useEffect, useState } from "react";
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
  const translate = (text, values = {}) => {
    if (typeof text !== "string") return text;
    const label = (locale !== "en" && messages[text]?.[locale]) || text;
    return label.replace(/\{(\w+)\}/g, (match, name) => values[name] ?? match);
  };
  return <LocaleContext.Provider value={{ locale, setLocale, t: translate }}>{children}</LocaleContext.Provider>;
}

export function useLocale() { return useContext(LocaleContext); }
