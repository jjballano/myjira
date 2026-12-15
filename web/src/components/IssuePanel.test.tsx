import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import type { IssueDetail } from '../types';
import { Description, EDIT_HINT_KEY, EDIT_HINT_MAX, Title } from './IssuePanel';

const issue = {
  key: 'ABC-1',
  summary: 'Un título',
  description: 'Hola',
  descriptionHtml: '<p>Hola <a href="https://example.com">enlace</a></p>',
} as IssueDetail;

const wrap = (ui: ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);
const prose = () => screen.getByText('Hola', { exact: false });
const singleClick = (el: Element) => fireEvent.click(el, { detail: 1 });
const doubleClick = (el: Element) => {
  fireEvent.click(el, { detail: 1 });
  fireEvent.click(el, { detail: 2 });
  fireEvent.dblClick(el, { detail: 2 });
};
const hint = () => screen.queryByRole('tooltip');
const count = () => Number(localStorage.getItem(EDIT_HINT_KEY));

beforeEach(() => {
  localStorage.clear();
  vi.useFakeTimers();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe('Description', () => {
  it('does not enter edit mode on a single click', () => {
    wrap(<Description issue={issue} />);
    singleClick(prose());
    act(() => vi.advanceTimersByTime(500));
    expect(screen.queryByRole('textbox')).toBeNull();
  });

  it('enters edit mode on a double click, without showing or counting the hint', () => {
    wrap(<Description issue={issue} />);
    doubleClick(prose());
    act(() => vi.advanceTimersByTime(500));
    expect(screen.getByRole('textbox')).toBeTruthy();
    expect(hint()).toBeNull();
    expect(localStorage.getItem(EDIT_HINT_KEY)).toBeNull();
  });

  it('shows the hint on a single click, persists the count and hides it after ~2s', () => {
    wrap(<Description issue={issue} />);
    singleClick(prose());
    expect(hint()).toBeNull(); // waits to rule out a double click
    act(() => vi.advanceTimersByTime(300));
    expect(hint()?.textContent).toBe('Doble clic para editar');
    expect(count()).toBe(1);
    act(() => vi.advanceTimersByTime(2000));
    expect(hint()).toBeNull();
  });

  it('hides the hint on mouse leave', () => {
    const { container } = wrap(<Description issue={issue} />);
    singleClick(prose());
    act(() => vi.advanceTimersByTime(300));
    expect(hint()).not.toBeNull();
    fireEvent.mouseLeave(container.querySelector('.description-view')!);
    expect(hint()).toBeNull();
  });

  it('shows the hint only the first 10 times', () => {
    wrap(<Description issue={issue} />);
    for (let i = 1; i <= EDIT_HINT_MAX + 2; i++) {
      singleClick(prose());
      act(() => vi.advanceTimersByTime(300));
      expect(hint() !== null).toBe(i <= EDIT_HINT_MAX);
      act(() => vi.advanceTimersByTime(2000));
    }
    expect(count()).toBe(EDIT_HINT_MAX);
  });

  it('never shows the hint once the stored count reached 10', () => {
    localStorage.setItem(EDIT_HINT_KEY, String(EDIT_HINT_MAX));
    wrap(<Description issue={issue} />);
    singleClick(prose());
    act(() => vi.advanceTimersByTime(300));
    expect(hint()).toBeNull();
    expect(count()).toBe(EDIT_HINT_MAX);
  });

  it('leaves links alone: no edit mode and no hint', () => {
    wrap(<Description issue={issue} />);
    const link = screen.getByText('enlace');
    link.addEventListener('click', (e) => e.preventDefault()); // jsdom can't navigate
    singleClick(link);
    doubleClick(link);
    act(() => vi.advanceTimersByTime(500));
    expect(screen.queryByRole('textbox')).toBeNull();
    expect(hint()).toBeNull();
  });
});

describe('Title', () => {
  it('is read-only until double-clicked', () => {
    wrap(<Title issue={issue} />);
    const title = screen.getByLabelText('Título') as HTMLTextAreaElement;
    singleClick(title);
    expect(title.readOnly).toBe(true);
    doubleClick(title);
    expect(title.readOnly).toBe(false);
    fireEvent.blur(title);
    expect(title.readOnly).toBe(true);
  });
});
