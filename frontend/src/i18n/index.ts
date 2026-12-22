import trLocale from '@shared/locales/tr.json';
import enLocale from '@shared/locales/en.json';
import zhLocale from '@shared/locales/zh.json';

export type LanguageCode = 'tr' | 'en' | 'zh';
export type LocaleCatalog = Record<string, string>;
export type LocaleKey = keyof typeof trLocale;
export type TemplateParams = Record<string, string | number | boolean | null | undefined>;

export type RichTextSegment =
  | { kind: 'text'; text: string; bold: boolean }
  | { kind: 'break' };

export const DEFAULT_LANGUAGE: LanguageCode = 'tr';

export const SUPPORTED_LANGUAGES: ReadonlyArray<{ code: LanguageCode; label: string }> = [
  { code: 'tr', label: 'Türkçe' },
  { code: 'en', label: 'English' },
  { code: 'zh', label: '简体中文' },
];

export const LOCALES: Record<LanguageCode, LocaleCatalog> = {
  tr: trLocale,
  en: enLocale,
  zh: zhLocale,
};

let currentLanguage: LanguageCode = DEFAULT_LANGUAGE;

export function normalizeLanguage(lang?: string | null): LanguageCode {
  const raw = String(lang ?? DEFAULT_LANGUAGE)
    .trim()
    .toLowerCase()
    .replace(/_/g, '-');
  if (raw === 'zh' || raw.startsWith('zh-')) {
    return 'zh';
  }
  if (raw === 'en' || raw.startsWith('en-')) {
    return 'en';
  }
  if (raw === 'tr' || raw.startsWith('tr-')) {
    return 'tr';
  }
  return DEFAULT_LANGUAGE;
}

export function getLanguage(): LanguageCode {
  return currentLanguage;
}

export function setLanguage(lang?: string | null): LanguageCode {
  currentLanguage = normalizeLanguage(lang);
  return currentLanguage;
}

const NUMERIC_SPEC_RE = /^([+])?(,)?(?:\.(\d+))?([fd])?$/;
const TOKEN_RE = /\{\{|\}\}|\{([^{}]+)\}/g;
const RICH_TAG_RE = /(<\/?b>|<br\s*\/?>)/gi;

function groupThousands(intPart: string): string {
  return intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}

function formatWithSpec(rawValue: string | number | boolean | null | undefined, spec: string): string | null {
  if (spec === '') {
    return rawValue === null || rawValue === undefined ? 'None' : String(rawValue);
  }
  const match = NUMERIC_SPEC_RE.exec(spec);
  if (!match) {
    return null;
  }
  const [, plusFlag, commaFlag, precisionStr, typeChar] = match;
  if (typeof rawValue !== 'number' && typeof rawValue !== 'boolean') {
    return null;
  }
  const num = Number(rawValue);
  if (!Number.isFinite(num)) {
    return String(rawValue);
  }

  const isNegative = num < 0 || Object.is(num, -0);
  const absNum = Math.abs(num);

  let body: string;
  if (typeChar === 'd') {
    if (precisionStr !== undefined) {
      return null;
    }
    if (!Number.isInteger(num)) {
      return null;
    }
    body = Math.trunc(absNum).toString();
  } else if (precisionStr !== undefined || typeChar === 'f') {
    const precision = precisionStr !== undefined ? Number(precisionStr) : 6;
    body = absNum.toFixed(precision);
  } else {
    body = String(absNum);
  }

  if (commaFlag === ',') {
    const dotIndex = body.indexOf('.');
    if (dotIndex >= 0) {
      body = `${groupThousands(body.slice(0, dotIndex))}${body.slice(dotIndex)}`;
    } else {
      body = groupThousands(body);
    }
  }

  const sign = isNegative ? '-' : plusFlag === '+' ? '+' : '';
  return `${sign}${body}`;
}

export function formatTemplate(template: string, params?: TemplateParams): string {
  if (!params || Object.keys(params).length === 0) {
    return template;
  }

  let failed = false;
  const formatted = template.replace(TOKEN_RE, (full, expr: string | undefined) => {
    if (full === '{{') return '{';
    if (full === '}}') return '}';
    if (expr === undefined) return full;

    const colonIdx = expr.indexOf(':');
    const name = colonIdx >= 0 ? expr.slice(0, colonIdx) : expr;
    const spec = colonIdx >= 0 ? expr.slice(colonIdx + 1) : '';

    if (!Object.prototype.hasOwnProperty.call(params, name)) {
      failed = true;
      return full;
    }

    const result = formatWithSpec(params[name], spec);
    if (result === null) {
      failed = true;
      return full;
    }
    return result;
  });

  return failed ? template : formatted;
}

export function t(
  key: LocaleKey | (string & {}),
  params?: TemplateParams,
  lang?: string | null,
): string {
  const code = lang !== undefined && lang !== null ? normalizeLanguage(lang) : currentLanguage;
  const catalog = LOCALES[code];
  const template = catalog[key] ?? LOCALES[DEFAULT_LANGUAGE][key] ?? key;
  if (params) {
    return formatTemplate(template, params);
  }
  return template;
}

export function parseRichTextSegments(input: string): RichTextSegment[] {
  if (!input) {
    return [];
  }

  const segments: RichTextSegment[] = [];
  let boldDepth = 0;
  let lastIndex = 0;

  const pushText = (text: string) => {
    if (!text) return;
    const bold = boldDepth > 0;
    const prev = segments[segments.length - 1];
    if (prev && prev.kind === 'text' && prev.bold === bold) {
      prev.text += text;
    } else {
      segments.push({ kind: 'text', text, bold });
    }
  };

  RICH_TAG_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = RICH_TAG_RE.exec(input)) !== null) {
    if (match.index > lastIndex) {
      pushText(input.slice(lastIndex, match.index));
    }
    const tag = match[0].toLowerCase();
    if (tag === '<b>') {
      boldDepth += 1;
    } else if (tag === '</b>') {
      boldDepth = Math.max(0, boldDepth - 1);
    } else {
      segments.push({ kind: 'break' });
    }
    lastIndex = match.index + match[0].length;
  }

  if (lastIndex < input.length) {
    pushText(input.slice(lastIndex));
  }

  return segments;
}

export function tRich(
  key: LocaleKey | (string & {}),
  params?: TemplateParams,
  lang?: string | null,
): RichTextSegment[] {
  return parseRichTextSegments(t(key, params, lang));
}
