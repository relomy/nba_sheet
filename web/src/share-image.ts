import { download, type CopyResult } from "./lineup-export";

/** What sharing did: it also names the button's brief confirmation. A cancelled share says nothing. */
export type ShareResult = CopyResult & { done?: "Shared" | "Copied" };

/** Whether this device shares an image through its own share sheet: a touch screen whose browser takes files. */
export function hasShareSheet(): boolean {
  if (!window.matchMedia?.("(pointer: coarse)").matches || !navigator.canShare) return false;
  return navigator.canShare({ files: [new File([], "lineup.png", { type: "image/png" })] });
}

/** Saves the image, when it could not go where it should have. */
async function save(image: Promise<File>, sheet: boolean): Promise<ShareResult> {
  try {
    const file = await image;
    download(file, file.name);
    return { ok: false, message: `${sheet ? "Sharing didn't work" : "The image couldn't be copied"}, so it was downloaded instead.` };
  } catch (error) {
    console.error(error);
    return { ok: false, message: "The image couldn't be made. Use Copy to share the lineup as text." };
  }
}

/**
 * Sends an image on its way: to the share sheet on a phone, to the clipboard elsewhere, and to a download when
 * neither works. Call it straight from the tap, and with a finished image where there is a share sheet: Safari refuses
 * both once slow work has come between. The clipboard may be given an image that is still being made.
 */
export async function shareImage(image: Promise<File>): Promise<ShareResult> {
  const sheet = hasShareSheet();
  try {
    if (sheet) {
      await navigator.share({ files: [await image] });
      return { ok: true, message: "Shared the image.", done: "Shared" };
    }
    await navigator.clipboard.write([new ClipboardItem({ "image/png": image })]);
    return { ok: true, message: "Copied the image.", done: "Copied" };
  } catch (error) {
    // Closing the sheet, or a second tap while it is open.
    if (sheet && error instanceof DOMException && ["AbortError", "InvalidStateError"].includes(error.name)) return { ok: true, message: "" };
    return save(image, sheet);
  }
}
