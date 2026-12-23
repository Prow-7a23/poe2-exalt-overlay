import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { setLanguage } from '@/i18n';
import { useAppStore } from '@/store/appStore';
import {
  AscendancyTab,
  BuildTab,
  HistoryTab,
  SessionTab,
  SettingsTab,
  TestTab,
} from '@/tabs/tools';
import {
  CraftTab,
  MarketTab,
  RegexFilterTab,
  ShopTab,
  UpgradeTab,
} from '@/tabs/core';
import {
  CheatsheetWindow,
  DashboardWindow,
  IngameDockWindow,
  ItemPreviewWindow,
  LiveSearchWindow,
  PriceOverlayWindow,
  StashHighlightWindow,
} from '@/windows';

afterEach(() => {
  cleanup();
  setLanguage('tr');
  useAppStore.getState().setLanguageLocal('tr');
  useAppStore.getState().setActiveTab(0);
  useAppStore.getState().setActiveModal(null);
});

describe('All 7 windows & 11 Dashboard tabs render without error across TR/EN/ZH', () => {
  const windowCases = [
    ['DashboardWindow', DashboardWindow],
    ['PriceOverlayWindow', PriceOverlayWindow],
    ['LiveSearchWindow', LiveSearchWindow],
    ['IngameDockWindow', IngameDockWindow],
    ['ItemPreviewWindow', ItemPreviewWindow],
    ['StashHighlightWindow', StashHighlightWindow],
    ['CheatsheetWindow', CheatsheetWindow],
  ] as const;

  it.each(windowCases)('renders window %s cleanly', (_name, Comp) => {
    const { container } = render(<Comp />);
    expect(container).toBeTruthy();
  });

  const tabCases = [
    ['MarketTab', MarketTab],
    ['ShopTab', ShopTab],
    ['UpgradeTab', UpgradeTab],
    ['CraftTab', CraftTab],
    ['RegexFilterTab', RegexFilterTab],
    ['SessionTab', SessionTab],
    ['BuildTab', BuildTab],
    ['AscendancyTab', AscendancyTab],
    ['TestTab', TestTab],
    ['HistoryTab', HistoryTab],
    ['SettingsTab', SettingsTab],
  ] as const;

  it.each(tabCases)('renders tab %s cleanly in TR, EN, and ZH', (_name, Comp) => {
    for (const lang of ['tr', 'en', 'zh'] as const) {
      setLanguage(lang);
      useAppStore.getState().setLanguageLocal(lang);
      const { container, unmount } = render(<Comp />);
      expect(container.innerHTML.length).toBeGreaterThan(0);
      unmount();
    }
  });

  it('switches DashboardWindow language live between TR, EN, and ZH', () => {
    render(<DashboardWindow />);
    expect(screen.getByRole('tab', { name: /Piyasa Gezgini/i })).toBeTruthy();

    fireEvent.click(document.getElementById('dash-lang-en')!);
    expect(useAppStore.getState().language).toBe('en');

    fireEvent.click(document.getElementById('dash-lang-zh')!);
    expect(useAppStore.getState().language).toBe('zh');
  });
});
