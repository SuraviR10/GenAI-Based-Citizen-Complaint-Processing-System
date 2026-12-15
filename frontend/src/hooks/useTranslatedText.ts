import { useState, useEffect } from 'react';
import { api } from '../lib/api';
import { LanguageCode } from '../lib/i18n';

const translationCache = new Map<string, string>();

function isAlreadyTargetScript(text: string, language: LanguageCode): boolean {
  if (language === 'Kannada') return /[\u0C80-\u0CFF]/.test(text);
  if (language === 'Hindi') return /[\u0900-\u097F]/.test(text);
  return true;
}

/**
 * Translates dynamic English issue titles, summaries, and municipal notices
 * into the active Kannada or Hindi UI language with in-memory caching.
 */
export function useTranslatedText(text: string | null | undefined, language: LanguageCode): string {
  const raw = text || '';
  const cacheKey = `${language}::${raw}`;

  const [translated, setTranslated] = useState<string>(() => {
    if (!raw || language === 'English' || isAlreadyTargetScript(raw, language)) {
      return raw;
    }
    return translationCache.get(cacheKey) || raw;
  });

  useEffect(() => {
    if (!raw || language === 'English' || isAlreadyTargetScript(raw, language)) {
      setTranslated(raw);
      return;
    }

    const cached = translationCache.get(cacheKey);
    if (cached) {
      setTranslated(cached);
      return;
    }

    let cancelled = false;
    setTranslated(raw);

    api
      .translateContent({
        text: raw,
        target_language: language,
        source_language: 'English'
      })
      .then((res) => {
        const out = res?.translated_text || raw;
        translationCache.set(cacheKey, out);
        if (!cancelled) {
          setTranslated(out);
        }
      })
      .catch(() => {
        if (!cancelled) setTranslated(raw);
      });

    return () => {
      cancelled = true;
    };
  }, [raw, language, cacheKey]);

  return translated;
}
