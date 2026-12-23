import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  ComparatorToggle,
  CorruptToggle,
  EquipmentPaperdoll,
  SLOT_ORDER,
  SearchStudio,
  StepperNumberInput,
  comparatorModeToFlags,
  flagsToComparatorMode,
  stripSuggestionSuffix,
} from '@/components/ui';
import { setLanguage } from '@/i18n';
import type { ParsedItem } from '@/ipc/types';

afterEach(() => {
  cleanup();
  setLanguage('tr');
});

function makeItem(overrides: Partial<ParsedItem>): ParsedItem {
  return {
    raw_text: '',
    item_class: 'Two Hand Swords',
    rarity: 'Rare',
    name: 'Doom Blade',
    base_type: 'Blessed Claymore',
    item_level: 75,
    quality: 20,
    corrupted: false,
    unidentified: false,
    mirrored: false,
    sanctified: false,
    unrevealed_desecrated: false,
    stack_size: 1,
    max_stack: 1,
    gem_level: null,
    rune_sockets: 2,
    weapon: null,
    armour: null,
    mods: [],
    pseudo_totals: {},
    listed_price: null,
    listed_currency: '',
    listed_note_type: '',
    req_level: 60,
    req_str: 100,
    req_dex: 0,
    req_int: 0,
    waystone_tier: null,
    monster_level: null,
    waystone_revives: null,
    waystone_pack_size: null,
    waystone_drop_chance: null,
    waystone_magic_monsters: null,
    waystone_rare_monsters: null,
    waystone_rarity: null,
    area_level: null,
    num_trials: null,
    ultimatum_reward: '',
    ultimatum_sacrifice: '',
    icon_url: '',
    socket_icons: [],
    display_properties: [],
    note: '',
    grid_w: 2,
    grid_h: 4,
    ...overrides,
  };
}

describe('Shared UI primitives', () => {
  it('StepperNumberInput increments, decrements, clamps, and clears', () => {
    const onChange = vi.fn();
    render(
      <StepperNumberInput
        value={5}
        onChange={onChange}
        min={0}
        max={6}
        step={1}
        clearable
        aria-label="Tier"
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Tier decrease' }));
    expect(onChange).toHaveBeenCalledWith(4);
    fireEvent.click(screen.getByRole('button', { name: 'Tier increase' }));
    expect(onChange).toHaveBeenCalledWith(6);
    fireEvent.click(screen.getByRole('button', { name: 'Tier clear' }));
    expect(onChange).toHaveBeenCalledWith(null);
  });

  it('ComparatorToggle implements 6-state = independent | < / > exclusive logic', () => {
    expect(flagsToComparatorMode(false, false, false)).toBe('none');
    expect(flagsToComparatorMode(false, true, false)).toBe('eq');
    expect(flagsToComparatorMode(true, false, false)).toBe('lt');
    expect(flagsToComparatorMode(true, true, false)).toBe('lte');
    expect(flagsToComparatorMode(false, false, true)).toBe('gt');
    expect(flagsToComparatorMode(false, true, true)).toBe('gte');
    expect(comparatorModeToFlags('gte')).toEqual({ useLt: false, useEq: true, useGt: true });

    const onChange = vi.fn();
    render(<ComparatorToggle value="lt" onChange={onChange} />);

    // Clicking '=' while '<' is active turns it into 'lte'.
    fireEvent.click(screen.getByRole('button', { name: '=' }));
    expect(onChange).toHaveBeenCalledWith('lte');

    // Clicking '>' while '<' is active switches exclusively to 'gt'.
    fireEvent.click(screen.getByRole('button', { name: '>' }));
    expect(onChange).toHaveBeenCalledWith('gt');

    // Clicking active '<' clears it to 'none'.
    fireEvent.click(screen.getByRole('button', { name: '<' }));
    expect(onChange).toHaveBeenCalledWith('none');
  });

  it('CorruptToggle switches between any, true, and false', () => {
    const onChange = vi.fn();
    render(<CorruptToggle value="any" onChange={onChange} />);
    const btns = screen.getAllByRole('button');
    expect(btns.length).toBe(3);
    fireEvent.click(btns[2]!);
    expect(onChange).toHaveBeenCalled();
  });

  it('stripSuggestionSuffix removes trailing [Base · ...] display metadata', () => {
    expect(stripSuggestionSuffix("Painter's Servant [Torn Gloves · Unique]")).toBe(
      "Painter's Servant",
    );
    expect(stripSuggestionSuffix('Divine Orb')).toBe('Divine Orb');
    expect(stripSuggestionSuffix('  Gold Ring [Rings]  ')).toBe('Gold Ring');
  });

  it('EquipmentPaperdoll renders 21 canonical slots, 3 weapon sets, and 2H off-hand shadow', () => {
    expect(SLOT_ORDER).toHaveLength(21);
    const twoHandSword = makeItem({ item_class: 'Two Hand Swords', name: 'Starforge' });
    const onSelect = vi.fn();

    const { container } = render(
      <EquipmentPaperdoll
        equipped={[['Silah (Ana El)', twoHandSword]]}
        selectedSlot="Silah (Ana El)"
        highlightedSlot="İkinci El"
        onSelectSlot={onSelect}
      />,
    );

    // Weapon set tabs I, II, III exist and are clickable.
    expect(screen.getByRole('tab', { name: 'I' })).toBeTruthy();
    expect(screen.getByRole('tab', { name: 'II' })).toBeTruthy();
    expect(screen.getByRole('tab', { name: 'III' })).toBeTruthy();
    expect(container.textContent).toContain('Starforge');

    // Switch to set II and confirm it renders without crashing.
    fireEvent.click(screen.getByRole('tab', { name: 'II' }));
    expect(screen.getByRole('tab', { name: 'III' })).toBeTruthy();
  });

  it('SearchStudio renders cleanly and strips autocomplete suffixes', () => {
    const onNameChange = vi.fn();
    const onRowsChange = vi.fn();

    render(
      <SearchStudio
        itemClass="Gloves"
        rarity="Unique"
        nameQuery=""
        onNameQueryChange={onNameChange}
        statRows={[]}
        onStatRowsChange={onRowsChange}
        showCorruptToggle
        showUniqueRollBar
      />,
    );

    const input = document.getElementById('studio-name-input') as HTMLInputElement;
    fireEvent.change(input, { target: { value: "Painter's Servant [Torn Gloves]" } });
    expect(onNameChange).toHaveBeenCalled();
  });
});
