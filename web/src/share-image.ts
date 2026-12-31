import { download, type CopyResult } from "./lineup-export";

/** What sharing did: it also names the button's brief confirmation. A cancelled share says nothing. */
export type ShareResult = CopyResult & { done?: "Shared" | "Copied" };

export const NO_IMAGE: CopyResult = { ok: false, message: "The image couldn't be made. Try again, or use Copy to share the lineup as text." };

/** Whether this device shares an image through its own share sheet: a touch screen whose browser takes files. */
export function hasShareSheet(): boolean {
  if (!window.matchMedia?.("(pointer: coarse)").matches || !navigator.canShare) return false;
  return navigator.canShare({ files: [new File([], "lineup.png", { type: "image/png" })] });
}

function save(file: File, why: string): ShareResult {
  download(file, file.name);
  return { ok: false, message: `${why}, so it was downloaded instead.` };
}

/**
 * Opens the phone's share sheet, or downloads the image when that is refused. Call it straight from the tap: it takes
 * a finished image because a browser refuses the sheet once slow work has come between.
 */
export async function openShareSheet(file: File): Promise<ShareResult> {
  try {
    await navigator.share({ files: [file] });
    return { ok: true, message: "Shared the image.", done: "Shared" };
  } catch (error) {
    // Closing the sheet, or a second tap while it is open.
    if (error instanceof DOMException && ["AbortError", "InvalidStateError"].includes(error.name)) return { ok: true, message: "" };
    return save(file, "Sharing didn't work");
  }
}

/** Copies the image, or downloads it when the clipboard is refused. The image may still be being made. */
export async function copyImage(image: Promise<File>): Promise<ShareResult> {
  try {
    await navigator.clipboard.write([new ClipboardItem({ "image/png": image })]);
    return { ok: true, message: "Copied the image.", done: "Copied" };
  } catch {
    try {
      return save(await image, "The image couldn't be copied");
    } catch (error) {
      console.error(error);
      return NO_IMAGE;
    }
  }
}
