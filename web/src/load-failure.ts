/** Why a request for a published file failed, and what the user is told about it. */
export type FailureReason = "unreachable" | "unsupported" | "unreadable";

/** Thrown by a parser for a file of a version this page doesn't know. */
export class UnsupportedVersionError extends Error {}

const TEXT: Record<FailureReason, string> = {
  unreachable: "Check your connection, then try again.",
  unsupported: "The published file is a version this page can't read. Expected version 1.",
  unreadable: "The published file can't be read.",
};

export const failureText = (reason: FailureReason) => TEXT[reason];

/** The reason when no JSON came back. A body that is not JSON did arrive, so the connection is not what to check. */
export const requestFailure = (cause: unknown): FailureReason => ((cause as Error).name === "SyntaxError" ? "unreadable" : "unreachable");

/** The reason for a file that arrived and was refused; the parser's own words go to the console only. */
export const refusal = (cause: unknown): FailureReason => (cause instanceof UnsupportedVersionError ? "unsupported" : "unreadable");
