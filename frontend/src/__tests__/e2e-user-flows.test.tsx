import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { ColumnDef } from '@tanstack/react-table';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ItemIcon, ResizableTable } from '@/components/ui';
import { setLanguage } from '@/i18n';
import * as commands from '@/ipc/commands';
import { MOCK_CONFIG, MOCK_RARE_BOW } from '@/ipc/mocks';
import type { EconomyQuote, PriceCheckResponse, TradeSearchResult } from '@/ipc/types';
import { useAppStore } from '@/store/appStore';
import { MarketTab } from '@/tabs/core';
import { resetHoverPreviewDedup } from '@/tabs/core/shared';
import {
  CheatsheetWindow,
  DashboardWindow,
  IngameDockWindow,
  ItemPreviewWindow,
  LiveSearchWindow,
  PriceOverlayWindow,
} from '@/windows';

function assertNoInteractiveInsideDragRegion(container: HTMLElement): void {
  const interactives = container.querySelectorAll('button, input, select, a, textarea');
  for (const el of Array.from(interactives)) {
    expect(
      el.closest('[data-tauri-drag-region]'),
      `Interactive element <${el.tagName.toLowerCase()}> "${el.textContent?.trim() || el.getAttribute('title') || ''}" must NOT sit inside [data-tauri-drag-region]`,
    ).toBeNull();
  }
}

beforeEach(() => {
  setLanguage('tr');
  useAppStore.getState().setLanguageLocal('tr');
  useAppStore.getState().setConfig({
    ...MOCK_CONFIG,
    chat_macros_enabled: true,
    quick_replies: ['ty ss', '1m'],
  });
  useAppStore.getState().setActiveTab(0);
  useAppStore.getState().setActiveModal(null);
  useAppStore.getState().setPriceCheck(null);
  useAppStore.getState().setItemPreview(null);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('Drag-region click-safety invariants', () => {
  it('places zero interactive elements inside [data-tauri-drag-region] across all frameless windows', () => {
    const cases = [
      ['IngameDockWindow', IngameDockWindow],
      ['PriceOverlayWindow', PriceOverlayWindow],
      ['LiveSearchWindow', LiveSearchWindow],
      ['CheatsheetWindow', CheatsheetWindow],
    ] as const;

    for (const [name, Comp] of cases) {
      const { container, unmount } = render(<Comp />);
      expect(() => assertNoInteractiveInsideDragRegion(container), name).not.toThrow();
      unmount();
    }

    // Also verify collapsed IngameDockWindow state.
    useAppStore.getState().setConfig({
      ...MOCK_CONFIG,
      ui_layout: { 'dock.collapsed': true },
    });
    const { container } = render(<IngameDockWindow />);
    assertNoInteractiveInsideDragRegion(container);
  });
});

describe('IngameDockWindow end-user click flows', () => {
  it('invokes the exact IPC command for every button in expanded and collapsed modes', async () => {
    const openWindowSpy = vi.spyOn(commands, 'openWindow').mockResolvedValue(undefined);
    const openTabSpy = vi.spyOn(commands, 'openDashboardTab').mockResolvedValue(undefined);
    const hideoutSpy = vi.spyOn(commands, 'sendHideoutAction').mockResolvedValue(undefined);
    const replySpy = vi.spyOn(commands, 'sendQuickReply').mockResolvedValue(undefined);
    const resizeSpy = vi.spyOn(commands, 'resizeWindow').mockResolvedValue(undefined);

    const { container } = render(<IngameDockWindow />);
    expect(resizeSpy).toHaveBeenCalledWith('ingame-dock', expect.any(Number), expect.any(Number));
    expect(container.innerHTML).not.toContain('shadow-[0_12px_36px');
    expect(container.innerHTML).not.toContain('bg-bg-overlay/95');
    expect(container.innerHTML).not.toContain('bg-bg-base/90');

    fireEvent.click(screen.getByRole('button', { name: 'Panel' }));
    expect(openWindowSpy).toHaveBeenCalledWith('dashboard');

    fireEvent.click(screen.getByRole('button', { name: /Dükkanım/i }));
    expect(openTabSpy).toHaveBeenCalledWith(1);

    fireEvent.click(screen.getByRole('button', { name: /Yükseltme/i }));
    expect(openTabSpy).toHaveBeenCalledWith(2);

    fireEvent.click(screen.getByRole('button', { name: /Craft/i }));
    expect(openTabSpy).toHaveBeenCalledWith(3);

    fireEvent.click(screen.getByRole('button', { name: 'HO' }));
    expect(hideoutSpy).toHaveBeenCalled();

    // Expand Quick Replies and send a preset reply.
    fireEvent.click(screen.getByRole('button', { name: /Yanıtlar/i }));
    fireEvent.click(screen.getByRole('button', { name: 'ty ss' }));
    expect(replySpy).toHaveBeenCalledWith('ty ss');

    // Open Cheatsheet via title button.
    const cheatBtn = document.querySelector('button[title*="Hızlı Kılavuz"], button[title*="Cheatsheet"], button[title*="速查"]');
    expect(cheatBtn).toBeTruthy();
    fireEvent.click(cheatBtn!);
    expect(openWindowSpy).toHaveBeenCalledWith('cheatsheet');

    // Open Live Search pill.
    const liveBtn = screen.getByRole('button', { name: /Canlı|Live|实时/i });
    fireEvent.click(liveBtn);
    expect(openWindowSpy).toHaveBeenCalledWith('live-search');

    // Collapse to compact pill and verify expand button brings full toolbar back.
    const collapseBtn = screen.getByRole('button', { name: /Daralt|Collapse|收起/i });
    fireEvent.click(collapseBtn);
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: 'Panel' })).toBeNull();
    });
    const expandBtn = screen.getByRole('button', { name: /Daralt|Collapse|收起/i });
    fireEvent.click(expandBtn);
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Panel' })).toBeTruthy();
    });
  });
});

describe('Icon resolution, ItemIcon fallback & MarketTab regression fixes', () => {
  it('resolves all PoE/PoE2 CDN formats and blocks unsafe schemes/traversal', () => {
    expect(
      commands.resolveIconUrl('https://assets.poe.ninja/poe2/items/stackablecurrency/currencyaddmodtorare.webp'),
    ).toBe('https://assets.poe.ninja/poe2/items/stackablecurrency/currencyaddmodtorare.webp');
    expect(
      commands.resolveIconUrl('https://cdn.poe2db.tw/image/Art/2DItems/Currency/Exalted.webp'),
    ).toBe('https://cdn.poe2db.tw/image/Art/2DItems/Currency/Exalted.webp');
    expect(commands.resolveIconUrl('//cdn.poe2db.tw/image/Art/test.webp')).toBe(
      'https://cdn.poe2db.tw/image/Art/test.webp',
    );
    expect(commands.resolveIconUrl('/poe2/items/stackablecurrency/alch.webp')).toBe(
      'https://assets.poe.ninja/poe2/items/stackablecurrency/alch.webp',
    );
    expect(commands.resolveIconUrl('/gen/image/abc/Item.png')).toBe(
      'https://web.poecdn.com/gen/image/abc/Item.png',
    );
    expect(commands.resolveIconUrl('/image/Art/foo.webp')).toBe(
      'https://cdn.poe2db.tw/image/Art/foo.webp',
    );
    expect(commands.resolveIconUrl('javascript:alert(1)')).toBe('');
    expect(commands.resolveIconUrl('../secret.png')).toBe('');
  });

  it('sets referrerPolicy="no-referrer" and cleanly degrades to monogram fallback on image error', () => {
    const { container } = render(
      <ItemIcon
        src="https://assets.poe.ninja/poe2/items/stackablecurrency/currencyupgradetorare.webp"
        alt="Orb of Alchemy"
      />,
    );
    const img = container.querySelector('img');
    expect(img).toBeTruthy();
    expect(img?.getAttribute('referrerpolicy')).toBe('no-referrer');

    fireEvent.error(img!);
    expect(container.querySelector('img')).toBeNull();
    expect(container.textContent?.trim()).toBe('O');
  });

  it('matches MarketTab Min/Ort/Maks to sparkline history and hides dangling dash for null listing_count', async () => {
    const alchemyQuote: EconomyQuote = {
      name: 'Orb of Alchemy',
      base_type: 'Orb of Alchemy',
      category: 'Currency',
      exalted_value: 1.18,
      divine_value: 0.0038,
      chaos_value: 0.1,
      change_7d: -45.6,
      sparkline: [0, -10, -25, -45.6],
      volume_exalted: 94800,
      listing_count: null,
      corrupted: false,
      icon_url: 'https://assets.poe.ninja/poe2/items/stackablecurrency/currencyupgradetorare.webp',
      source: 'poe.ninja',
      variant: '',
    };
    useAppStore.setState({ quotes: [alchemyQuote] });

    const { container } = render(<MarketTab />);
    await waitFor(() => {
      expect(screen.getAllByText('Orb of Alchemy').length).toBeGreaterThan(0);
    });

    const pageText = container.textContent ?? '';
    // Reconstructed history for [0, -10, -25, -45.6] anchored at 1.18 Ex spans 1.18 .. ~2.17 Ex (never 0.54 Ex).
    expect(pageText).toMatch(/Min:\s*1\.18 Ex/);
    expect(pageText).toMatch(/Maks:\s*2\.17 Ex/);
    expect(pageText).not.toContain('0.54 Ex');

    // Volume cell must not render a dangling "—" second line when listing_count is null.
    expect(pageText).toContain('94.8k Ex');
    const volCells = Array.from(container.querySelectorAll('div')).filter(
      (div) => div.textContent?.trim() === '94.8k Ex',
    );
    expect(volCells.length).toBeGreaterThan(0);
    expect(volCells[0]?.parentElement?.children.length).toBe(1);
  });
});

describe('DashboardWindow, PriceOverlayWindow & ItemPreviewWindow hydration flows', () => {
  it('consumes pending tab and modal actions on DashboardWindow mount and switches header actions', async () => {
    vi.spyOn(commands, 'consumePendingUiActions').mockResolvedValue({
      tab: 2,
      modal: 'quick-search',
    });
    const openWindowSpy = vi.spyOn(commands, 'openWindow').mockResolvedValue(undefined);

    render(<DashboardWindow />);
    await waitFor(() => {
      expect(useAppStore.getState().activeTab).toBe(2);
      expect(useAppStore.getState().activeModal).toBe('quick-search');
    });

    // Close Quick Search, then click Live / Dock / Cheatsheet / What's New header buttons.
    useAppStore.getState().setActiveModal(null);
    fireEvent.click(document.getElementById('dash-btn-live-search')!);
    expect(openWindowSpy).toHaveBeenCalledWith('live-search');
    fireEvent.click(document.getElementById('dash-btn-dock')!);
    expect(openWindowSpy).toHaveBeenCalledWith('ingame-dock');
    fireEvent.click(document.getElementById('dash-btn-cheatsheet')!);
    expect(openWindowSpy).toHaveBeenCalledWith('cheatsheet');
    fireEvent.click(document.getElementById('dash-btn-whats-new')!);
    expect(useAppStore.getState().activeModal).toBe('whats-new');
  });

  it('hydrates PriceOverlayWindow from getLastPriceCheck and hides preview on Close/Escape', async () => {
    const fakeResp: PriceCheckResponse = {
      context: {
        item: MOCK_RARE_BOW,
        league: 'Standard',
        rates: {
          league: 'Standard',
          exalted_per_divine: 200,
          exalted_per_chaos: 10,
          currency_to_exalted: { exalted: 1, divine: 200, chaos: 10 },
          fetched_at: 1,
          source: 'mock',
        },
        economy_quote: null,
        unidentified_candidates: [],
        filter_rows: [],
        trade_url: 'https://www.pathofexile.com/trade2',
        mode: 'trade_rare',
      },
      icon_url: '',
      trade_result: null,
      grade: null,
      equipped_slot: 'Silah (Ana El)',
    };
    vi.spyOn(commands, 'getLastPriceCheck').mockResolvedValue(fakeResp);
    const hidePreviewSpy = vi.spyOn(commands, 'hideItemPreview').mockResolvedValue(undefined);
    const hideWindowSpy = vi.spyOn(commands, 'hideWindow').mockResolvedValue(undefined);

    render(<PriceOverlayWindow />);
    await waitFor(() => {
      expect(screen.getByText(/Gale Song/)).toBeTruthy();
    });

    fireEvent.keyDown(window, { key: 'Escape' });
    expect(hidePreviewSpy).toHaveBeenCalled();
    expect(hideWindowSpy).toHaveBeenCalledWith('price-overlay');
  });

  it('hydrates ItemPreviewWindow from getLastItemPreview on mount with opaque shadowless card and auto-resize', async () => {
    vi.spyOn(commands, 'getLastItemPreview').mockResolvedValue({
      item: MOCK_RARE_BOW,
      visible: true,
    });
    const resizeSpy = vi.spyOn(commands, 'resizeWindow').mockResolvedValue(undefined);

    const { container } = render(<ItemPreviewWindow />);
    await waitFor(() => {
      expect(screen.getByText(/Gale Song/)).toBeTruthy();
    });
    expect(container.innerHTML).toContain('bg-bg-void');
    expect(container.innerHTML).not.toContain('bg-bg-void/95');
    expect(container.innerHTML).toContain('!shadow-none');
    expect(resizeSpy).toHaveBeenCalledWith('item-preview', expect.any(Number), expect.any(Number));
  });

  it('deduplicates ResizableTable hover events and clears preview on action cell, scroll, and unmount', () => {
    resetHoverPreviewDedup();
    interface Row {
      id: string;
      name: string;
    }
    const rows: Row[] = [
      { id: 'r1', name: 'Agnar' },
      { id: 'r2', name: 'Starforge' },
    ];
    const columns: ColumnDef<Row, unknown>[] = [
      { id: 'name', accessorKey: 'name', header: 'Name' },
      {
        id: 'actions',
        header: 'Actions',
        meta: { isAction: true },
        cell: () => <button type="button">Hideout</button>,
      },
    ];
    const onHover = vi.fn();

    const { container, unmount } = render(
      <ResizableTable data={rows} columns={columns} getRowId={(r) => r.id} onRowHoverItem={onHover} />,
    );

    const row1 = container.querySelector('tr[data-row-id="r1"]')!;
    fireEvent.mouseEnter(row1);
    fireEvent.mouseMove(row1);
    fireEvent.mouseMove(row1);
    expect(onHover).toHaveBeenCalledTimes(1);
    expect(onHover).toHaveBeenLastCalledWith(rows[0], expect.anything());

    // Hovering action cell suppresses preview immediately.
    const actionCell = row1.querySelector('td[data-is-action="true"]')!;
    fireEvent.mouseEnter(actionCell);
    expect(onHover).toHaveBeenCalledTimes(2);
    expect(onHover).toHaveBeenLastCalledWith(null, null);

    // Re-enter row 1, then scroll container to clear preview.
    fireEvent.mouseEnter(row1);
    expect(onHover).toHaveBeenCalledTimes(3);
    const scroller = container.querySelector('.overflow-auto')!;
    fireEvent.scroll(scroller);
    expect(onHover).toHaveBeenCalledTimes(4);
    expect(onHover).toHaveBeenLastCalledWith(null, null);

    // Re-enter row 1, then unmount to guarantee cleanup.
    fireEvent.mouseEnter(row1);
    unmount();
    expect(onHover).toHaveBeenLastCalledWith(null, null);
  });

  it('clears previous MarketTab live trade listings when switching selected quote', async () => {
    resetHoverPreviewDedup();
    const quoteA: EconomyQuote = {
      name: 'Agnar',
      base_type: 'Vampiric Longsword',
      category: 'UniqueWeapons',
      exalted_value: 406,
      divine_value: 2,
      chaos_value: 35,
      change_7d: 1.2,
      sparkline: [0, 1.2],
      volume_exalted: 5000,
      listing_count: 10,
      corrupted: false,
      icon_url: '',
      source: 'poe.ninja',
      variant: '',
    };
    const quoteB: EconomyQuote = {
      ...quoteA,
      name: 'Starforge',
      base_type: 'Infernal Sword',
      exalted_value: 900,
    };
    const fakePcResp: PriceCheckResponse = {
      context: {
        item: MOCK_RARE_BOW,
        league: 'Standard',
        rates: {
          league: 'Standard',
          exalted_per_divine: 200,
          exalted_per_chaos: 10,
          currency_to_exalted: { exalted: 1, divine: 200, chaos: 10 },
          fetched_at: 1,
          source: 'mock',
        },
        economy_quote: quoteA,
        unidentified_candidates: [],
        filter_rows: [],
        trade_url: 'https://www.pathofexile.com/trade2',
        mode: 'trade_unique',
      },
      icon_url: '',
      trade_result: null,
      grade: null,
      equipped_slot: '',
    };
    const fakeTradeRes: TradeSearchResult = {
      query_id: 'q1',
      total: 1,
      trade_url: 'https://www.pathofexile.com/trade2/search/poe2/Standard/q1',
      unique_seller_count: 1,
      listings: [
        {
          listing_id: 'lst-agnar-1',
          seller: 'SellerAgnar#1111',
          indexed: '2026-12-23T12:00:00Z',
          age_text: '5m',
          original_amount: 406,
          original_currency: 'exalted',
          exalted_value: 406,
          divine_value: 2,
          sale_type: 'securable',
          gold_fee: 1000,
          item_name: 'Agnar',
          item_level: 80,
          corrupted: false,
          seller_url: '',
          parsed_item: MOCK_RARE_BOW,
          hideout_token: '',
          whisper_token: '',
          whisper_text: '',
          continue_token: '',
          note: '',
          icon_url: '',
        },
      ],
      median_exalted: 406,
      min_exalted: 406,
      max_exalted: 406,
      suggested_exalted: 406,
      warning: null,
      error: null,
    };

    vi.spyOn(commands, 'fetchEconomyQuotes').mockResolvedValue([quoteA, quoteB]);
    vi.spyOn(commands, 'searchEconomyItems').mockResolvedValue([quoteA, quoteB]);
    vi.spyOn(commands, 'getUniqueStatOptions').mockResolvedValue([]);
    vi.spyOn(commands, 'priceCheckText').mockResolvedValue(fakePcResp);
    vi.spyOn(commands, 'searchTradeContext').mockResolvedValue(fakeTradeRes);
    const hidePreviewSpy = vi.spyOn(commands, 'hideItemPreview').mockResolvedValue(undefined);

    useAppStore.setState({ quotes: [quoteA, quoteB] });
    render(<MarketTab />);
    await waitFor(() => {
      expect(screen.getAllByText('Agnar').length).toBeGreaterThan(0);
      expect(screen.getAllByText('Starforge').length).toBeGreaterThan(0);
    });

    // Run live search for Agnar and confirm seller renders.
    const liveBtn = screen.getByRole('button', { name: /Canlı Ara|Live Search/i });
    fireEvent.click(liveBtn);
    await waitFor(() => {
      expect(screen.getByText('SellerAgnar#1111')).toBeTruthy();
    });

    // Switch quote to Starforge; stale Agnar listing must disappear and preview must hide.
    fireEvent.click(screen.getByText('Starforge'));
    await waitFor(() => {
      expect(screen.queryByText('SellerAgnar#1111')).toBeNull();
    });
    expect(hidePreviewSpy).toHaveBeenCalled();
  });
});
