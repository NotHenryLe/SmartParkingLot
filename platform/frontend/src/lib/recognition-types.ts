/** The recognition shapes, as the API's generated types name them. */

import type { components } from "@/types/api";

type S = components["schemas"];

export type RecognitionOut = S["RecognitionOut"];
export type RecognitionSummary = S["RecognitionSummary"];
export type AnalyzeResult = S["AnalyzeResult"];
export type VehicleAnalysis = S["VehicleAnalysis"];
export type PlateAnalysis = S["PlateAnalysis"];
export type CharBoxOut = S["CharBoxOut"];
export type BodyTypeScore = S["BodyTypeScore"];
export type QualityCheckResult = S["QualityCheckResult"];
export type FieldResult = S["FieldResult"];
export type MeasuredConfidence = S["MeasuredConfidence"];
export type PlateJudgement = S["PlateJudgement"];
export type VehicleJudgement = S["VehicleJudgement"];
export type StandalonePlateJudgement = S["StandalonePlateJudgement"];
export type RecognitionLabel = S["RecognitionLabel"];
export type RecognitionLabelIn = S["RecognitionLabelIn"];
export type CompareIn = S["CompareIn"];
export type CompareOut = S["CompareOut"];
export type RecognitionStats = S["RecognitionStats"];
export type FieldStats = S["FieldStats"];
export type PlateLineStats = S["PlateLineStats"];
export type BucketStats = S["BucketStats"];
export type QualityStats = S["QualityStats"];
export type RecognitionConfusion = S["RecognitionConfusion"];
export type ModelSetInfo = S["ModelSetInfo"];
export type RecognitionSettings = S["RecognitionSettings"];

export type QualityCheck = S["QualityCheck"];
export type CheckStatus = S["CheckStatus"];
export type ConfidenceLevel = S["ConfidenceLevel"];
export type VehicleView = S["VehicleView"];
export type AppearanceVerdict = S["AppearanceVerdict"];
export type RecognitionField = S["RecognitionField"];
export type PlateLineType = S["PlateLineType"];
export type PlateBgClass = S["PlateBgClass"];
export type VehicleType = S["VehicleType"];
export type VehicleClass = S["VehicleClass"];
export type ColorName = S["ColorName"];
export type PlateIssue = S["PlateIssue"];
export type ExitHoldReason = S["ExitHoldReason"];
export type ExitVerdict = S["ExitVerdict"];
export type DuplicateOut = S["DuplicateOut"];
export type DuplicateOutcome = S["DuplicateOutcome"];
export type SessionOut = S["SessionOut"];
export type DetectionOrigin = S["DetectionOrigin"];
export type GateCheck = S["GateCheck"];
export type GateCheckRow = S["GateCheckRow"];
export type GateCheckStats = S["GateCheckStats"];
export type SendToGateOut = S["SendToGateOut"];
