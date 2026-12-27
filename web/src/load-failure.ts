/** Why a request for a published file failed, and what the user is told about it. */
export type FailureReason = "unreachable" | "server" | "unsupported" | "no-players" | "unreadable";

/** Thrown by a parser for a file of a version this page doesn't know. */
export class UnsupportedVersionError extends Error {}

/** Thrown by a parser for a file whose list of players is missing. */
export class NoPlayersError extends Error {}

class ServerError extends Error {}

const TEXT: Record<FailureReason, string> = {
  unreachable: "Check your connection, then try again.",
  server: "Something went wrong on the server. Try again in a moment.",
  unsupported: "The published file is a version this page can't read. Expected version 1.",
  "no-players": "This NFL file has no players.",
  unreadable: "The published file can't be read.",
};

export const failureText = (reason: FailureReason) => TEXT[reason];

/** Throws for an answer that is an HTTP error, so it is not taken for a lost connection. */
export function checkAnswer(response: Response): void {
  if (!response.ok) throw new ServerError(`HTTP ${response.status}`);
}

/** Throws unless the file is version 1. A file that names no version is unreadable, not of another one. */
export function checkVersion(found: unknown, message: string): void {
  if (found !== 1) throw found === undefined ? new Error(message) : new UnsupportedVersionError(message);
}

/** The reason when no JSON came back. A body that is not JSON did arrive, so the connection is not what to check. */
export const requestFailure = (cause: unknown): FailureReason =>
  cause instanceof ServerError ? "server" : (cause as Error).name === "SyntaxError" ? "unreadable" : "unreachable";

/** The reason for a file that arrived and was refused; the parser's own words go to the console only. */
export const refusal = (cause: unknown): FailureReason =>
  cause instanceof UnsupportedVersionError ? "unsupported" : cause instanceof NoPlayersError ? "no-players" : "unreadable";
