import { checkVersion } from "./load-failure";
import { eligible, SLOTS, type LineupPick, type Player, type Slot } from "./model";

export type SlateSnapshot = {
  schemaVersion: 1;
  snapshotId: string;
  slate: { name: string; date: string; site: "DraftKings"; contestType: string; salaryCap: number };
  source: { name: string; updatedAt: string };
  capturedAt: string;
  metric: string;
  players: Player[];
  recommendation: { picks: LineupPick[]; points: number; salary: number };
  topLineups?: TopLineups;
};

/** The pipeline's top lineups: how many were found, and in how many each player appears. */
export type TopLineups = { count: number; appearances: Map<string, number> };

const record = (value: unknown): value is Record<string, unknown> => Boolean(value && typeof value === "object" && !Array.isArray(value));
const nonempty = (value: unknown): value is string => typeof value === "string" && value.trim().length > 0;
const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);
const timestamp = (value: unknown): value is string => nonempty(value)
  && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value)
  && !Number.isNaN(Date.parse(value));

const isCount = (value: unknown): value is number => typeof value === "number" && Number.isInteger(value);

function parseTopLineups(raw: unknown, ids: Set<string>): TopLineups | undefined {
  if (raw === undefined) return undefined;
  if (!record(raw) || !isCount(raw.count) || raw.count < 1) throw new Error("Top lineups need a whole-number total of at least 1.");
  if (!record(raw.appearances)) throw new Error("Top lineups need an appearances object keyed by player ID.");
  const appearances = new Map<string, number>();
  for (const [id, count] of Object.entries(raw.appearances)) {
    if (!ids.has(id)) throw new Error(`Top lineups name an unknown player: ${id}.`);
    if (!isCount(count) || count < 0 || count > raw.count) throw new Error(`Top lineups count for player ${id} must be a whole number from 0 to ${raw.count}.`);
    appearances.set(id, count);
  }
  return { count: raw.count, appearances };
}

export function parseSnapshot(value: unknown): SlateSnapshot {
  const unsupported = "Unsupported snapshot schema. Expected version 1.";
  if (!record(value)) throw new Error(unsupported);
  checkVersion(value.schemaVersion, unsupported);
  const slate = value.slate;
  const source = value.source;
  if (!nonempty(value.snapshotId) || !record(slate) || !record(source)) throw new Error("Snapshot identity, slate, and source are required.");
  if (!nonempty(slate.name) || !timestamp(slate.date) || slate.site !== "DraftKings" || !nonempty(slate.contestType) || !finite(slate.salaryCap) || slate.salaryCap <= 0) {
    throw new Error("Slate needs a name, valid date, DraftKings site, contest type, and positive salary cap.");
  }
  if (slate.salaryCap !== 50000) throw new Error("This Classic DraftKings optimizer currently supports the $50,000 salary cap only.");
  if (slate.contestType !== "Classic") throw new Error("This browser optimizer currently supports Classic slates only.");
  if (!nonempty(source.name) || !timestamp(source.updatedAt) || !timestamp(value.capturedAt) || !nonempty(value.metric)) {
    throw new Error("Source name, source update time, capture time, and projection metric are required.");
  }
  if (!Array.isArray(value.players) || value.players.length < 8) throw new Error("Snapshot needs a player pool with at least eight players.");
  const ids = new Set<string>();
  const players = value.players.map((entry): Player => {
    if (!record(entry) || !nonempty(entry.id) || !nonempty(entry.name) || !nonempty(entry.team) || !Array.isArray(entry.positions) || !entry.positions.length || !entry.positions.every((position) => ["PG", "SG", "SF", "PF", "C"].includes(String(position))) || !finite(entry.salary) || entry.salary < 0 || !finite(entry.projection) || entry.projection < 0 || !finite(entry.minutes) || entry.minutes < 0) {
      throw new Error("Every player needs an ID, name, team, eligibility, nonnegative salary, projection, and minutes.");
    }
    if (entry.ownership !== undefined && (!finite(entry.ownership) || entry.ownership < 0 || entry.ownership > 100)) {
      throw new Error(`Player ${entry.id} ownership must be a number from 0 to 100 when present.`);
    }
    if (entry.tipoff !== undefined && !timestamp(entry.tipoff)) {
      throw new Error(`Player ${entry.id} tip-off must be a timestamp when present.`);
    }
    if (ids.has(entry.id)) throw new Error(`Duplicate player ID: ${entry.id}`);
    ids.add(entry.id);
    return { id: entry.id, name: entry.name, team: entry.team, positions: entry.positions, salary: entry.salary, projection: entry.projection, minutes: entry.minutes, ...(entry.ownership === undefined ? {} : { ownership: entry.ownership }), ...(entry.tipoff === undefined ? {} : { tipoff: entry.tipoff }), locked: false, excluded: false };
  });
  const raw = value.recommendation;
  if (!record(raw) || !Array.isArray(raw.picks) || raw.picks.length !== SLOTS.length || !finite(raw.points) || !finite(raw.salary)) {
    throw new Error("Published recommendation needs eight slot assignments and totals.");
  }
  const byId = new Map(players.map((player) => [player.id, player]));
  const used = new Set<string>();
  const slots = new Set<Slot>();
  const picks = raw.picks.map((entry): LineupPick => {
    if (!record(entry) || !nonempty(entry.playerId) || !(SLOTS as readonly Slot[]).includes(entry.slot as Slot)) throw new Error("Recommendation has an invalid player or roster slot.");
    const player = byId.get(entry.playerId);
    if (!player || used.has(player.id) || slots.has(entry.slot as Slot) || !eligible(player, entry.slot as Slot) || player.projection <= 0) {
      throw new Error(`Recommendation assignment is invalid for player ${entry.playerId}.`);
    }
    used.add(player.id);
    slots.add(entry.slot as Slot);
    return { player, slot: entry.slot as Slot };
  });
  const salary = picks.reduce((sum, pick) => sum + pick.player.salary, 0);
  const points = picks.reduce((sum, pick) => sum + pick.player.projection, 0);
  if (salary > slate.salaryCap || Math.abs(raw.salary - salary) > 0.01 || Math.abs(raw.points - points) > 0.05) {
    throw new Error("Published recommendation totals do not match its pool, or exceed the salary cap.");
  }
  if (slots.size !== SLOTS.length) throw new Error("Published recommendation must fill every DraftKings roster slot exactly once.");
  const topLineups = parseTopLineups(value.topLineups, ids);
  return { schemaVersion: 1, snapshotId: value.snapshotId, slate: slate as SlateSnapshot["slate"], source: source as SlateSnapshot["source"], capturedAt: value.capturedAt, metric: value.metric, players, recommendation: { picks, points, salary }, ...(topLineups ? { topLineups } : {}) };
}

export function snapshotVersion(snapshot: SlateSnapshot): string {
  return `${snapshot.snapshotId}:${snapshot.source.updatedAt}:${snapshot.capturedAt}`;
}
