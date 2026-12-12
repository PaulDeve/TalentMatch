import { api } from "./api";

export type CallStatus = "draft" | "open" | "evaluation" | "optimization" | "preliminary_results" | "finished" | "cancelled";
export type OptimizationMethod = "lexicographic" | "weighted_sum";
export type OptimizationStatus = "queued" | "running" | "optimal" | "feasible" | "infeasible" | "unresolved" | "time_limit" | "solver_error";

export interface CallOption {
  id: number;
  name: string;
  academic_period: string;
  status: CallStatus;
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface CompatibilityBucket {
  label: string;
  lower_bound: number;
  upper_bound: number;
  count: number;
}

export interface VacancyAnalytics {
  vacancy_id: number;
  title: string;
  company_name: string;
  capacity: number;
  matching_run_id: number | null;
  matching_computed_at: string | null;
  evaluated_pairs: number;
  eligible_pairs: number;
  review_required_pairs: number;
  ineligible_pairs: number;
  assigned_students: number | null;
}

export interface OptimizationAnalytics {
  run_id: number;
  method: OptimizationMethod;
  solver: string;
  status: OptimizationStatus;
  student_count: number;
  eligible_pair_count: number;
  assigned_students: number;
  unassigned_students: number;
  capacity_utilization_percent: string | null;
  compatibility_score_sum: string | null;
  runtime_seconds: string | null;
  completed_at: string | null;
}

export interface AnalyticsAssignment {
  student_code: string;
  student_name: string | null;
  vacancy_id: number;
  vacancy_title: string;
  company_name: string;
  compatibility_score: string;
  matching_run_id: number;
}

export interface CallAnalytics {
  call_id: number;
  call_name: string;
  academic_period: string;
  call_status: CallStatus;
  participant_count: number;
  vacancy_count: number;
  current_total_capacity: number;
  latest_matching_run_count: number;
  evaluated_pairs: number;
  eligible_pairs: number;
  review_required_pairs: number;
  ineligible_pairs: number;
  eligible_rate_percent: string | null;
  mean_eligible_compatibility: string | null;
  compatibility_buckets: CompatibilityBucket[];
  vacancies: VacancyAnalytics[];
  latest_optimization: OptimizationAnalytics | null;
  assignments: AnalyticsAssignment[];
}

export async function getCallOptions() {
  return (await api.get<Page<CallOption>>("/calls", { params: { limit: 100 } })).data;
}

export async function getCallAnalytics(callId: number) {
  return (await api.get<CallAnalytics>(`/analytics/calls/${callId}`)).data;
}
