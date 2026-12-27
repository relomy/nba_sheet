import { act, fireEvent, screen } from "@testing-library/react";

/** The heading line's button that names the slate on screen and opens the menu. */
export const slateButton = () => screen.getByRole<HTMLButtonElement>("button", { name: /^Slate:/ });
export const chosenSlate = () => slateButton().value;
export const slateMenu = () => screen.queryByRole("dialog", { name: "Slate" });

export function openSlates(): HTMLElement {
  if (!slateMenu()) fireEvent.click(slateButton());
  return screen.getByRole("dialog", { name: "Slate" });
}

export const closeSlates = () => { if (slateMenu()) fireEvent.keyDown(slateMenu()!, { key: "Escape" }); };

/** Opens the menu first, so callers must not wrap this in `act`, which would hold back the menu's render. */
export async function chooseSlate(key: string) {
  const row = openSlates().querySelector(`[data-slate="${key}"]`)!;
  await act(async () => { fireEvent.click(row); });
}

/** A row as "name · time". */
const rowText = (row: Element) => [...row.childNodes].map((node) => node.textContent).filter(Boolean).join(" · ");

/** The menu's rows, all of them or one heading's; the menu is closed again. */
export function slateRows(heading?: string): string[] {
  const menu = openSlates();
  const within = heading ? menu.querySelector(`[role="group"][aria-label="${heading}"]`) : menu;
  const rows = [...(within?.querySelectorAll("[data-slate]") ?? [])].map(rowText);
  closeSlates();
  return rows;
}

export function slateHeadings(): (string | null)[] {
  const headings = [...openSlates().querySelectorAll('[role="group"]')].map((group) => group.getAttribute("aria-label"));
  closeSlates();
  return headings;
}
