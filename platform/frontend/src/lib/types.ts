/**
 * Hand-written mirrors of the API models, used until `npm run gen:types` has
 * been run against a live backend.
 *
 * The generated file is src/types/api.d.ts and is the authority - it comes from
 * the backend's own OpenAPI document, and CI fails if it drifts (doc 06 s3).
 * These aliases exist so the app type-checks in a clean clone, before anything
 * has been generated.
 */

import type {
  AppearanceVerdict,
  DuplicateOut,
  ExitHoldReason,
  ExitVerdict,
  PlateIssue,
} from "@/lib/recognition-types";

export type SlotState = "free" | "occupied" | "unknown";
export type Source = "camera" | "ultrasonic" | "manual" | "ground_truth";
export type PrimarySource = "camera" | "ultrasonic";
export type SessionStatus = "pending" | "open" | "closed" | "abandoned" | "force_closed";
export type CardStatus = "available" | "in_use" | "blocked" | "lost";
export type VehicleType =
  | "sedan" | "suv_crossover" | "hatchback" | "pickup" | "van_minibus" | "truck"
  | "scooter" | "underbone" | "manual_moto" | "big_bike" | "electric_moto" | "other";
export type ColorName =
  | "white" | "black" | "silver" | "grey" | "red" | "blue"
  | "green" | "yellow" | "orange" | "brown_beige" | "other";
export type VehicleClass = "motorbike" | "car";

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface BoardZone {
  id: number;
  name: string;
  label: string | null;
  accepts: VehicleClass | null;
  total: number;
  free: number;
  occupied: number;
  unknown: number;
}

export interface AvailabilityClass {
  vehicle_class: VehicleClass;
  total: number;
  free: number;
  occupied: number;
  unknown: number;
}

export interface BoardSlot {
  code: string;
  state: SlotState;
}

export interface Availability {
  total: number;
  free: number;
  occupied: number;
  unknown: number;
  zones: BoardZone[];
  classes: AvailabilityClass[];
  slots: BoardSlot[];
  updated_at: string;
  stale: boolean;
}

export interface Slot {
  id: number;
  zone_id: number;
  code: string;
  polygon: [number, number][] | null;
  map_polygon: Point[] | null;
  accepts: VehicleClass;
  sonar_node_id: string | null;
  sonar_index: number | null;
  primary_source: PrimarySource;
  is_active: boolean;
  created_at: string;
  state: SlotState;
  fill_ratio: number | null;
  distance_mm: number | null;
  source: Source | null;
  confidence: number | null;
  updated_at: string | null;
  camera_state: SlotState | null;
  ultrasonic_state: SlotState | null;
  disagree: boolean;
}

export interface Zone {
  id: number;
  name: string;
  camera_url: string | null;
  node_id: string | null;
  calibration_frame_ref: string | null;
  /** Every slot in the zone has this class (spec 2026-10-01 section 6). */
  accepts: VehicleClass;
  slot_count: number;
  created_at: string;
}

export interface ParkingSession {
  id: number;
  card_uid: string | null;
  vehicle_id: number | null;
  slot_id: number | null;
  slot_code: string | null;
  link_confidence: "high" | "low" | null;
  plate_in: string | null;
  plate_in_conf: number | null;
  plate_out: string | null;
  plate_out_conf: number | null;
  plate_in_original: string | null;
  vehicle_type: VehicleType | null;
  color_name: ColorName | null;
  color_hex: string | null;
  entry_gate: string | null;
  exit_gate: string | null;
  entry_ts: string | null;
  exit_ts: string | null;
  duration_s: number | null;
  fee: number | null;
  status: SessionStatus;
  needs_review: boolean;
  mismatch_flag: boolean;
  sim: boolean;
  image_in_ref: string | null;
  image_out_ref: string | null;
  plate_crop_in_ref: string | null;
  plate_crop_out_ref: string | null;
  created_at: string;
  vehicle_class: VehicleClass | null;
  /** Stored when the card was read at entry (spec 2026-10-01 section 5). */
  card_kind: CardKind | null;
  /** The registered tag's plate as it was at entry. */
  tag_plate: string | null;
  /** The engine's verdict at entry: the tag's plate failed plates_match against plate_in. */
  tag_mismatch: boolean;
  // Plan 4d: what the gate captures showed. Optional so older fixtures still type-check.
  plate_in_readable?: boolean | null;
  plate_in_issues?: PlateIssue[];
  plate_in_source?: "ocr" | "manual" | null;
  plate_out_readable?: boolean | null;
  plate_out_issues?: PlateIssue[];
  exit_hold_reason?: ExitHoldReason | null;
  held?: boolean;
  held_at?: string | null;
  appearance_verdict?: AppearanceVerdict | null;
  appearance_score?: number | null;
  /** A username, or "simulator". */
  released_by?: string | null;
  released_at?: string | null;
  recognition_in_id?: number | null;
  recognition_out_id?: number | null;
  // Plan 5a: the gate guard. Optional as above.
  /** Why the two vehicles were judged as they were, as finished sentences. */
  appearance_reasons?: string[];
  /** The guard's answer. */
  exit_verdict?: ExitVerdict | null;
  /** A username. */
  exit_verdict_by?: string | null;
  exit_verdict_at?: string | null;
  /** What the exit camera saw; vehicle_type and color_name are the entry's. */
  vehicle_type_out?: VehicleType | null;
  color_name_out?: ColorName | null;
  /** The other sessions on this plate, settled ones too. */
  duplicates?: DuplicateOut[];
}

export interface Vehicle {
  id: number;
  plate_norm: string;
  plate_text: string | null;
  vehicle_type: VehicleType | null;
  color_name: ColorName | null;
  color_hex: string | null;
  first_seen: string;
  last_seen: string;
  visit_count: number;
  inconsistent: boolean;
}

export type CardKind = "guest" | "registered";

/** The vehicle a registered tag is bound to. */
export interface CardVehicle {
  id: number;
  plate_text: string | null;
  vehicle_class: VehicleClass | null;
  owner_name: string | null;
  owner_ref: string | null;
}

export interface Card {
  uid: string;
  label: string | null;
  status: CardStatus;
  kind: CardKind;
  issued_at: string;
  blocked_reason: string | null;
  open_session_id: number | null;
  vehicle: CardVehicle | null;
}

/** Body of PUT /api/v1/cards/{uid}/registration, and CardCreate.registration. */
export interface CardRegistration {
  plate: string;
  vehicle_class: VehicleClass;
  owner_name: string | null;
  owner_ref: string | null;
}

export interface Node {
  id: string;
  kind: "gate" | "zone" | "sonar" | "board";
  label: string | null;
  fw_version: string | null;
  ip: string | null;
  last_seen: string | null;
  online: boolean;
  age_s: number | null;
  cpu_pct: number | null;
  mem_pct: number | null;
  temp_c: number | null;
  rssi: number | null;
  created_at: string;
  /** Set when an admin retired the node (spec 2026-10-01 section 2.1). */
  retired_at: string | null;
}

export interface GateStatus {
  gate_id: string;
  /** From the gate node's config; null when none is configured. */
  direction: "entry" | "exit" | null;
  online: boolean;
  barrier: string | null;
  last_action: string | null;
  last_reason: string | null;
  updated_at: string | null;
}

export interface Alert {
  id: number;
  ts: string;
  severity: "info" | "warning" | "critical";
  kind: string;
  entity: string | null;
  entity_id: string | null;
  message: string;
  acknowledged_by: number | null;
  acknowledged_at: string | null;
}

export interface AuditEntry {
  id: number;
  ts: string;
  user_id: number | null;
  username: string | null;
  action: string;
  entity: string | null;
  entity_id: string | null;
  detail: Record<string, unknown> | null;
  ip: string | null;
}

export interface OccupancyPoint {
  bucket: string;
  zone_id: number | null;
  avg_occupied: number;
  avg_total: number;
  occupancy_pct: number;
}

export interface TrafficPoint {
  bucket: string;
  entries: number;
  exits: number;
}

export interface DwellStats {
  count: number;
  median_s: number | null;
  p95_s: number | null;
  mean_s: number | null;
  histogram: { lower_s: number; upper_s: number; count: number }[];
}

export interface DistributionItem {
  key: string;
  label: string;
  count: number;
  hex: string | null;
}

export interface HeatmapCell {
  dow: number;
  hour: number;
  occupancy_pct: number;
  samples: number;
}

export interface SlotTurnover {
  slot_id: number;
  code: string;
  occupations: number;
  total_occupied_s: number;
}

export interface ConfusionMatrix {
  source: Source;
  true_positive: number;
  false_positive: number;
  true_negative: number;
  false_negative: number;
}

export interface SourceMetrics {
  source: Source;
  n: number;
  accuracy: number | null;
  precision: number | null;
  recall: number | null;
  f1: number | null;
  confusion: ConfusionMatrix;
  period: string;
}

export interface LatencyStats {
  source: Source;
  n: number;
  median_ms: number | null;
  p95_ms: number | null;
  min_ms: number | null;
  max_ms: number | null;
}

export interface EvaluationMetrics {
  from_ts: string;
  to_ts: string;
  metrics: SourceMetrics[];
  latency: LatencyStats[];
}

export interface Disagreement {
  ts: string;
  slot_id: number;
  slot_code: string;
  camera_state: SlotState;
  ultrasonic_state: SlotState;
  camera_fill_ratio: number | null;
  ultrasonic_distance_mm: number | null;
  ground_truth: SlotState | null;
}

export interface ThresholdSweepPoint {
  threshold: number;
  accuracy: number;
  precision: number | null;
  recall: number | null;
  f1: number | null;
  n: number;
}

export interface SlotHistoryPoint {
  ts: string;
  state: SlotState;
  fill_ratio: number | null;
  distance_mm: number | null;
  source: Source;
  confidence: number | null;
  node_id: string | null;
  sim: boolean;
}

export type FeeMode = "flat" | "block";
export type NightBasis = "entry" | "exit" | "overlap";

export interface FeePolicy {
  id: number;
  name: string;
  vehicle_class: VehicleClass | null;
  mode: FeeMode;
  flat_fee: number;
  night_flat_fee: number | null;
  /** "HH:MM:SS", lot time. */
  night_from: string | null;
  night_basis: NightBasis;
  curfew_at: string | null;
  overtime_block_minutes: number;
  overtime_block_fee: number;
  overnight_fee: number | null;
  free_minutes: number;
  first_block_minutes: number;
  first_block_fee: number;
  additional_block_minutes: number;
  additional_block_fee: number;
  daily_cap: number | null;
  currency: string;
  is_active: boolean;
}

/** The body of POST and PATCH /api/v1/settings/fee_policy. */
export type FeePolicyInput = Omit<FeePolicy, "id">;

export interface FeeQuote {
  duration_s: number;
  fee: number;
  currency: string;
  policy_id: number | null;
  breakdown: string;
}

/** GET /api/v1/stats/summary. */
export interface StatsSummary {
  vehicles_inside: number;
  needs_review: number;
  entries_today: number;
  revenue_today: { motorbike: number; car: number };
}

export interface User {
  id: number;
  username: string;
  role: "admin" | "operator" | "viewer";
  is_active: boolean;
  created_at: string;
}

/** One frame off the admin WebSocket. */
export interface LiveEvent {
  type: string;
  data?: Record<string, unknown>;
}

/** "lane" is a traffic lane's centre line: an open path in driving order (spec 2026-09-19). */
export type LotFeatureKind = "plaza" | "road" | "aisle" | "lane";
/** [x, z] in metres on the lot plan: +x east, +z north. */
export type Point = [number, number];
/** [min_x, min_z, max_x, max_z]. */
export type Bounds = [number, number, number, number];

export interface LotFeature {
  kind: LotFeatureKind;
  label: string | null;
  polygon: Point[];
}

export interface LotPlanZone {
  id: number;
  label: string | null;
  accepts: VehicleClass | null;
}

export interface LotPlanSlot {
  code: string;
  zone_id: number;
  accepts: VehicleClass;
  map_polygon: Point[] | null;
}

export interface LotPlanGate {
  label: string;
  direction: "entry" | "exit" | null;
  accepts: VehicleClass | null;
  map_xy: Point;
}

/** GET /api/public/lot-plan. */
export interface LotPlan {
  bounds: Bounds;
  zones: LotPlanZone[];
  slots: LotPlanSlot[];
  gates: LotPlanGate[];
  features: LotFeature[];
}

export interface LotMapZone extends LotPlanZone {
  name: string;
  node_id: string | null;
}

export interface LotMapGate extends LotPlanGate {
  node_id: string;
  online: boolean;
}

/** GET /api/v1/lot-map. */
export interface LotMap {
  bounds: Bounds;
  zones: LotMapZone[];
  slots: Slot[];
  gates: LotMapGate[];
  features: LotFeature[];
}

/** What LotPlan draws; both LotPlan and LotMap satisfy it. */
export interface LotGeometry {
  bounds: Bounds;
  zones: LotPlanZone[];
  slots: Array<Pick<LotPlanSlot, "code" | "zone_id" | "map_polygon">>;
  gates: LotPlanGate[];
  features: LotFeature[];
}
