import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { ColumnDef } from '@tanstack/react-table';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ItemIcon, ResizableTable } from '@/components/ui';
import { setLanguage } from '@/i18n';
import * as commands from '@/ipc/commands';
import { emitEvent } from '@/ipc/events';
import { MOCK_APP_INFO, MOCK_CONFIG, MOCK_RARE_BOW } from '@/ipc/mocks';
import type {
  EconomyQuote,
  PriceCheckResponse,
  TradeSearchResult,
  UpdateInfo,
  UpdateInstallResponse,
} from '@/ipc/types';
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
import { UpdateDialogModal } from '@/windows/modals';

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

describe('In-app auto-updater flows', () => {
  const makeUpdateInfo = (overrides: Partial<UpdateInfo> = {}): UpdateInfo => ({
    current_version: '2.3.0',
    latest_version: '2.4.0',
    tag_name: 'v2.4.0',
    title: 'PoE2 Exalt Overlay v2.4.0',
    release_notes: 'In-app auto-updater restored.',
    published_at: '2026-12-23T12:00:00Z',
    release_url: 'https://github.com/akinba/poe2-exalt-overlay/releases/tag/v2.4.0',
    asset_name: 'PoE2-Exalt-Overlay_2.4.0_x64-setup.exe',
    download_url: 'https://github.com/akinba/poe2-exalt-overlay/releases/download/v2.4.0/PoE2-Exalt-Overlay_2.4.0_x64-setup.exe',
    asset_size: 10_000_000,
    asset_kind: 'setup',
    sha256: 'a'.repeat(64),
    is_update_available: true,
    install_mode: 'installed',
    ...overrides,
  });

  beforeEach(() => {
    useAppStore.setState({
      appInfo: { ...MOCK_APP_INFO, updated_from: null },
      updateInfo: null,
      activeModal: null,
    });
  });

  it('shows primary in-app install button for setup and portable, updates progress, and supports cancel', async () => {
    // 1) Setup mode: shows install button, invokes updaterInstallUpdate, updates live progress bar, cancels.
    let resolveInstall: ((value: UpdateInstallResponse) => void) | null = null;
    const installSpy = vi.spyOn(commands, 'updaterInstallUpdate').mockImplementation(
      () =>
        new Promise<UpdateInstallResponse>((resolve) => {
          resolveInstall = resolve;
        }),
    );
    const cancelSpy = vi.spyOn(commands, 'updaterCancelInstall').mockResolvedValue(true);

    const setupInfo = makeUpdateInfo({ asset_kind: 'setup', install_mode: 'installed' });
    const { rerender } = render(<UpdateDialogModal open info={setupInfo} onClose={() => {}} />);

    const installBtn = screen.getByRole('button', { name: /Şimdi Güncelle ve Yeniden Başlat/i });
    expect(installBtn).toBeTruthy();

    fireEvent.click(installBtn);
    await waitFor(() => expect(installSpy).toHaveBeenCalledTimes(1));

    await act(async () => {
      await emitEvent('update-progress', {
        stage: 'downloading',
        downloaded: 4_500_000,
        total: 10_000_000,
        pct: 45,
        message: '',
      });
    });

    await waitFor(() => {
      expect(screen.getByText(/%45/)).toBeTruthy();
      const bar = document.querySelector('.bg-gold-bright') as HTMLElement | null;
      expect(bar?.style.width).toBe('45%');
    });

    const cancelBtn = screen.getByRole('button', { name: /İptal/i });
    fireEvent.click(cancelBtn);
    await waitFor(() => expect(cancelSpy).toHaveBeenCalledTimes(1));

    await act(async () => {
      resolveInstall?.({
        mode: 'installed',
        launched: false,
        installer_path: '/tmp/setup.exe',
        backup_path: '',
        updated_from: '2.3.0',
      });
    });

    // 2) Portable mode: primary button is also rendered and enabled.
    const portableInfo = makeUpdateInfo({
      asset_kind: 'portable_zip',
      install_mode: 'portable',
      asset_name: 'PoE2-Exalt-Overlay_2.4.0_x64-portable.zip',
    });
    rerender(<UpdateDialogModal open info={portableInfo} onClose={() => {}} />);
    await waitFor(() => {
      const btn = screen.getByRole('button', { name: /Şimdi Güncelle ve Yeniden Başlat/i });
      expect((btn as HTMLButtonElement).disabled).toBe(false);
    });
  });

  it('auto-opens UpdateDialogModal once, renders header pill, and does not reopen WhatsNewModal infinitely', async () => {
    vi.spyOn(commands, 'consumePendingUiActions').mockResolvedValue({ tab: null, modal: null });
    vi.spyOn(commands, 'hideItemPreview').mockResolvedValue(undefined);
    vi.spyOn(commands, 'fetchEconomyQuotes').mockResolvedValue([]);
    vi.spyOn(commands, 'searchEconomyItems').mockResolvedValue([]);
    vi.spyOn(commands, 'getChangelog').mockResolvedValue([]);

    // Startup with update available -> pill visible and update modal opens once.
    const updateInfo = makeUpdateInfo();
    useAppStore.setState({
      appInfo: { ...MOCK_APP_INFO, updated_from: null },
      config: { ...MOCK_CONFIG, auto_check_updates: true, show_whats_new: true },
      updateInfo,
      activeModal: null,
    });

    const { unmount } = render(<DashboardWindow />);
    await waitFor(() => {
      expect(document.getElementById('dash-btn-update-available')).toBeTruthy();
      expect(useAppStore.getState().activeModal).toBe('update');
    });

    // Closing the update modal must not immediately re-open it.
    act(() => {
      useAppStore.getState().setActiveModal(null);
    });
    await waitFor(() => {
      expect(useAppStore.getState().activeModal).toBeNull();
    });
    unmount();

    // Post-upgrade startup with updated_from set -> WhatsNewModal opens once and stays closed.
    useAppStore.setState({
      appInfo: { ...MOCK_APP_INFO, updated_from: '2.3.0' },
      config: { ...MOCK_CONFIG, auto_check_updates: true, show_whats_new: true },
      updateInfo: null,
      activeModal: null,
    });

    render(<DashboardWindow />);
    await waitFor(() => {
      expect(useAppStore.getState().activeModal).toBe('whats-new');
    });

    act(() => {
      useAppStore.getState().setActiveModal(null);
    });
    await waitFor(() => {
      expect(useAppStore.getState().activeModal).toBeNull();
    });
  });
});

describe('Native overlay drag & dock error feedback', () => {
  it('initiates beginWindowDrag on handle pointerdown and skips Panel/HO buttons', async () => {
    const dragSpy = vi.spyOn(commands, 'beginWindowDrag').mockResolvedValue(true);
    const endSpy = vi.spyOn(commands, 'endWindowDrag').mockResolvedValue(undefined);
    vi.spyOn(commands, 'resizeWindow').mockResolvedValue(undefined);

    const { container } = render(<IngameDockWindow />);
    const handle = container.querySelector('[data-drag-handle="ingame-dock"]') as HTMLElement;
    expect(handle).toBeTruthy();

    // Clicking Panel or HO buttons must NOT start a drag.
    fireEvent(
      screen.getByRole('button', { name: 'Panel' }),
      new MouseEvent('pointerdown', { button: 0, bubbles: true, cancelable: true }),
    );
    fireEvent(
      screen.getByRole('button', { name: 'HO' }),
      new MouseEvent('pointerdown', { button: 0, bubbles: true, cancelable: true }),
    );
    expect(dragSpy).not.toHaveBeenCalled();

    // Pressing on the drag handle starts native drag and pointerup finishes it.
    fireEvent(handle, new MouseEvent('pointerdown', { button: 0, bubbles: true, cancelable: true }));
    await waitFor(() => expect(dragSpy).toHaveBeenCalledWith('ingame-dock'));

    fireEvent(window, new MouseEvent('pointerup', { button: 0, bubbles: true }));
    await waitFor(() => expect(endSpy).toHaveBeenCalledTimes(1));
  });

  it('renders visible error toast inside IngameDockWindow when sendHideoutAction rejects', async () => {
    vi.spyOn(commands, 'resizeWindow').mockResolvedValue(undefined);
    const adminMsg =
      'PoE 2 yönetici olarak çalışıyor — kısayollar ve sohbet komutları için uygulamayı da Yönetici olarak çalıştırın.';
    vi.spyOn(commands, 'sendHideoutAction').mockRejectedValue(new Error(adminMsg));

    render(<IngameDockWindow />);
    fireEvent.click(screen.getByRole('button', { name: 'HO' }));

    await waitFor(() => {
      expect(screen.getByRole('status').textContent).toContain(adminMsg);
    });
  });
});
