import { describe, expect, it, vi } from 'vitest';
import {
  isTauriRuntime,
  parseItemText,
  resolveIconUrl,
  searchStatCatalog,
  getConfig,
  saveConfig,
  getHistory,
  fetchCurrencyRates,
} from '@/ipc/commands';
import { emitEvent, listenEvent } from '@/ipc/events';
import { handleMockCommand } from '@/ipc/mocks';

describe('IPC layer & browser mocks', () => {
  it('detects non-Tauri runtime in jsdom and runs mock fallbacks cleanly', async () => {
    expect(isTauriRuntime()).toBe(false);

    const cfg = await getConfig();
    expect(cfg.language).toBe('tr');
    expect('poesessid' in cfg).toBe(false);
    expect(typeof cfg.poesessid_set).toBe('boolean');

    const saved = await saveConfig({ language: 'en', instant_buyout_only: false });
    expect(saved.language).toBe('en');
    expect(saved.instant_buyout_only).toBe(false);

    // Reset back to tr for downstream tests.
    await saveConfig({ language: 'tr', instant_buyout_only: true });

    const parsed = await parseItemText('Item Class: Bows\nRarity: Rare\nTest Bow');
    expect(parsed.base_type.length).toBeGreaterThan(0);

    const rates = await fetchCurrencyRates('Standard', false);
    expect(rates.exalted_per_divine).toBeGreaterThan(0);

    const stats = await searchStatCatalog('life', '', 10);
    expect(Array.isArray(stats)).toBe(true);

    const history = await getHistory();
    expect(Array.isArray(history)).toBe(true);
  });

  it('guards resolveIconUrl against unsafe schemes and traversal', () => {
    expect(resolveIconUrl('')).toBe('');
    expect(resolveIconUrl('javascript:alert(1)')).toBe('');
    expect(resolveIconUrl('https://web.poecdn.com/gen/image/test.png')).toBe(
      'https://web.poecdn.com/gen/image/test.png',
    );
    expect(resolveIconUrl('poe-icon://localhost/currency/divine.png')).toBe(
      'poe-icon://localhost/currency/divine.png',
    );
    expect(resolveIconUrl('../secret.png')).toBe('');
    expect(resolveIconUrl('currency/exalted.png')).toBe('poe-icon://localhost/currency/exalted.png');
  });

  it('handles browser CustomEvent pub/sub fallback including navigate-tab payloads', async () => {
    const received: unknown[] = [];
    const unlisten = await listenEvent('navigate-tab', (payload) => {
      received.push(payload);
    });

    await emitEvent('navigate-tab', { index: 2, tab: 'upgrade' });
    await emitEvent('navigate-tab', { tab: 4 });
    unlisten();
    await emitEvent('navigate-tab', { tab: 9 });

    expect(received).toEqual([{ index: 2, tab: 'upgrade' }, { tab: 4 }]);
  });

  it('handles direct mock invocation for key multi-word camelCase commands', async () => {
    const spy = vi.fn(async () => handleMockCommand('build_regex', { activeKeys: ['rarity'], lang: 'tr' }));
    const res = (await spy()) as { pattern?: string };
    expect(typeof res?.pattern).toBe('string');
  });
});
