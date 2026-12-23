import { createElement } from 'react';
import { render } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import {
  DEFAULT_LANGUAGE,
  LOCALES,
  formatTemplate,
  getLanguage,
  normalizeLanguage,
  parseRichTextSegments,
  setLanguage,
  t,
} from '@/i18n';
import { RichText } from '@/i18n/RichText';

const PLACEHOLDER_RE = /\{([^{}]+)\}/g;

function extractPlaceholders(template: string): string[] {
  const matches: string[] = [];
  PLACEHOLDER_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = PLACEHOLDER_RE.exec(template)) !== null) {
    if (match[1] !== undefined) {
      matches.push(match[1]);
    }
  }
  return matches.sort();
}

describe('i18n locale parity', () => {
  afterEach(() => {
    setLanguage(DEFAULT_LANGUAGE);
  });

  it('has exact 1,559 keys and identical key sets across tr, en, and zh', () => {
    const trKeys = Object.keys(LOCALES.tr).sort();
    const enKeys = Object.keys(LOCALES.en).sort();
    const zhKeys = Object.keys(LOCALES.zh).sort();

    expect(trKeys.length).toBe(1559);
    expect(enKeys.length).toBe(1559);
    expect(zhKeys.length).toBe(1559);
    expect(enKeys).toEqual(trKeys);
    expect(zhKeys).toEqual(trKeys);
  });

  it('has identical placeholders and format specs across tr, en, and zh', () => {
    const keys = Object.keys(LOCALES.tr).sort();
    const mismatches: Array<{ key: string; tr: string[]; en: string[]; zh: string[] }> = [];

    for (const key of keys) {
      const trPh = extractPlaceholders(LOCALES.tr[key] ?? '');
      const enPh = extractPlaceholders(LOCALES.en[key] ?? '');
      const zhPh = extractPlaceholders(LOCALES.zh[key] ?? '');

      if (
        JSON.stringify(trPh) !== JSON.stringify(enPh) ||
        JSON.stringify(trPh) !== JSON.stringify(zhPh)
      ) {
        mismatches.push({ key, tr: trPh, en: enPh, zh: zhPh });
      }
    }

    expect(mismatches).toEqual([]);
  });

  it('defaults to tr and normalizes zh-CN / zh_Hans / en / unknown codes', () => {
    expect(DEFAULT_LANGUAGE).toBe('tr');
    expect(getLanguage()).toBe('tr');

    expect(normalizeLanguage('zh-CN')).toBe('zh');
    expect(normalizeLanguage('zh_Hans')).toBe('zh');
    expect(normalizeLanguage('ZH-hant')).toBe('zh');
    expect(normalizeLanguage('zh')).toBe('zh');
    expect(normalizeLanguage('en-US')).toBe('en');
    expect(normalizeLanguage('en_GB')).toBe('en');
    expect(normalizeLanguage('tr-TR')).toBe('tr');
    expect(normalizeLanguage('fr-FR')).toBe('tr');
    expect(normalizeLanguage(null)).toBe('tr');

    expect(setLanguage('zh-CN')).toBe('zh');
    expect(getLanguage()).toBe('zh');
    expect(t('app.tray.tooltip')).toBe('PoE2 Exalt Overlay');
  });

  it('formats Python templates faithfully ({name}, {name:.Nf}, {name:,.Nf})', () => {
    expect(formatTemplate('Hello {name}!', { name: 'Exile' })).toBe('Hello Exile!');
    expect(formatTemplate('{val:.0f} Ex', { val: 145.4 })).toBe('145 Ex');
    expect(formatTemplate('{val:.1f} DPS', { val: 299.66 })).toBe('299.7 DPS');
    expect(formatTemplate('{val:.2f}%', { val: 6.5 })).toBe('6.50%');
    expect(formatTemplate('{val:,.0f} Ex', { val: 1234567.2 })).toBe('1,234,567 Ex');
    expect(formatTemplate('{val:,.1f} Ex', { val: 12345.67 })).toBe('12,345.7 Ex');
    expect(formatTemplate('{val:,.2f} Ex', { val: -1234.5 })).toBe('-1,234.50 Ex');
    expect(formatTemplate('Literal {{braces}} {x}', { x: 42 })).toBe('Literal {braces} 42');
    expect(formatTemplate('Missing {a} {b}', { a: 1 })).toBe('Missing {a} {b}');

    expect(t('stat.dps_q20', { val: 299.74 }, 'en')).toContain('299.7');
    expect(t('stat.crit', { val: 6.5 }, 'tr')).toContain('6.50%');
    expect(t('craft.echo.warn_price', { price: 1234.6 }, 'zh')).toContain('1235');
  });

  it('parses whitelisted <b> and <br/> tags safely without trusting arbitrary HTML', () => {
    expect(
      parseRichTextSegments('Line 1 <b>bold</b><br/>Line 2 <script>alert(1)</script>'),
    ).toEqual([
      { kind: 'text', text: 'Line 1 ', bold: false },
      { kind: 'text', text: 'bold', bold: true },
      { kind: 'break' },
      { kind: 'text', text: 'Line 2 <script>alert(1)</script>', bold: false },
    ]);

    expect(parseRichTextSegments('</b>safe <b>nested <b>inner</b> outer</b>')).toEqual([
      { kind: 'text', text: 'safe ', bold: false },
      { kind: 'text', text: 'nested inner outer', bold: true },
    ]);

    const { container } = render(
      createElement(RichText, { text: t('dash.craft.affix_dist', { pre: 2, suf: 3 }, 'en') }),
    );
    expect(container.querySelector('strong')?.textContent).toBe('2 Prefix · 3 Suffix');

    const xss = render(
      createElement(RichText, { text: '<b>ok</b><br/><img src=x onerror="alert(1)">' }),
    );
    expect(xss.container.querySelector('img')).toBeNull();
    expect(xss.container.querySelector('strong')?.textContent).toBe('ok');
    expect(xss.container.querySelector('br')).not.toBeNull();
    expect(xss.container.textContent).toContain('<img src=x onerror="alert(1)">');
  });
});
