/**
 * Central API client for MediTwin AI v2.
 * - Attaches the access token to every request.
 * - On a 401 it silently tries ONE refresh (tokens are rotated server-side) and retries; if that fails the user is logged out.
 */
import axios, { AxiosError, InternalAxiosRequestConfig } from "axios";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";
export const api = axios.create({ baseURL: BASE });

const ACCESS = "meditwin_access_token";
const REFRESH = "meditwin_refresh_token";
export const tokens = {
  get access() { return typeof window === "undefined" ? null : localStorage.getItem(ACCESS); },
  get refresh() { return typeof window === "undefined" ? null : localStorage.getItem(REFRESH); },
  set(a: string, r: string) { localStorage.setItem(ACCESS, a); localStorage.setItem(REFRESH, r); },
  clear() { localStorage.removeItem(ACCESS); localStorage.removeItem(REFRESH); },
};

api.interceptors.request.use((config) => {
  const t = tokens.access;
  if (t) config.headers.Authorization = `Bearer ${t}`;
  return config;
});

let refreshing: Promise<boolean> | null = null;
async function tryRefresh(): Promise<boolean> {
  const r = tokens.refresh;
  if (!r) return false;
  try {
    const { data } = await axios.post<TokenResponse>(`${BASE}/auth/refresh`, { refresh_token: r });
    tokens.set(data.access_token, data.refresh_token);
    return true;
  } catch {
    tokens.clear();
    return false;
  }
}

api.interceptors.response.use(
  (res) => res,
  async (error: AxiosError) => {
    const original = error.config as (InternalAxiosRequestConfig & { _retried?: boolean }) | undefined;
    const isAuthCall = original?.url?.includes("/auth/");
    if (error.response?.status === 401 && original && !original._retried && !isAuthCall) {
      original._retried = true;
      refreshing = refreshing ?? tryRefresh().finally(() => { refreshing = null; });
      if (await refreshing) return api(original);
      if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) window.location.href = "/login";
    }
    return Promise.reject(error);
  }
);

export function errorMessage(err: unknown, fallback = "Something went wrong. Please try again."): string {
  const e = err as AxiosError<{ detail?: unknown }>;
  const d = e?.response?.data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d.length) return d.map((x: { msg?: string }) => x.msg ?? "").filter(Boolean).join("; ").replace(/Value error, /g, "");
  return fallback;
}

// ---------------- types ----------------
export type UserRole = "admin" | "nurse" | "reception" | "lab_tech" | "radiology_tech" | "patient" | "doctor";
export interface User {
  id: string; email: string; full_name: string; role: UserRole; is_active: boolean; must_change_password: boolean; email_verified: boolean; mfa_enabled: boolean;
  mfa_setup_required: boolean; is_platform_admin: boolean; organization_name: string | null; phone: string | null; notify_email: boolean; notify_sms: boolean; notify_whatsapp: boolean;
}
export interface LoginResponse { access_token: string | null; refresh_token: string | null; token_type: string; must_change_password: boolean; mfa_required: boolean; mfa_token: string | null }
export interface TokenResponse { access_token: string; refresh_token: string; token_type: string; must_change_password: boolean }

export interface Patient {
  id: string; user_id: string; full_name: string; email: string; date_of_birth: string | null; gender: string | null;
  blood_group: string | null; height_cm: number | null; weight_kg: number | null; emergency_contact_name: string | null;
  emergency_contact_phone: string | null; ai_consent: boolean; ai_consent_at: string | null; created_at: string;
}
export interface Vitals {
  id: string; patient_id: string; heart_rate: number | null; bp_systolic: number | null; bp_diastolic: number | null; spo2: number | null;
  temperature: number | null; blood_sugar: number | null; respiration: number | null; on_oxygen: boolean; consciousness: string;
  news2_score: number | null; news2_band: string | null; recorded_at: string;
}
export interface News2 { score: number; band: string; complete: boolean; missing: string[]; parts: Record<string, number | null>; response: string; monitoring_frequency: string }
export interface VitalsRecorded { vitals: Vitals; news2: News2; alert_raised: boolean }
export interface AlertLog { id: string; patient_id: string; trigger_vital: string; threshold: number; message: string; sent_via: string; sent_at: string }
export interface BoardRow { patient_id: string; full_name: string; news2_score: number | null; news2_band: string | null; heart_rate: number | null; spo2: number | null; bp_systolic: number | null; temperature: number | null; recorded_at: string }

export interface LabResult {
  id: string; code: string; name: string; value: number; unit: string; reported_value: number; reported_unit: string; low: number | null; high: number | null;
  ref_text: string; flag: string; severity: number; interpretation: string | null; notes: string[]; delta: { previous_value: number; pct_change: number; flagged: boolean } | null;
  source: string; verified: boolean;
}
export interface Calculated { code: string; name: string; value: number | string; unit: string; interpretation: string | null }
export interface Explanation { amended?: boolean; amend_reason?: string | null; version?: number; summary: string; items: { code: string; text: string }[]; when_to_seek_care?: string; language?: string; ai_assisted?: boolean; approved_by?: string }
export interface LabOrder {
  id: string; patient_id: string; patient_name: string | null; panels: string[]; priority: string; status: string; has_critical: boolean; created_at: string;
  collected_at: string | null; released_at: string | null; accession_no: string | null; referring_doctor: string | null; sample_verified: boolean; version: number; amended_at: string | null; amend_reason: string | null;
  unconfirmed_ranges: string[]; n_results: number; n_unverified: number; results: LabResult[] | null; calculated: Calculated[] | null;
  ai_draft: Explanation | null; explanation: Explanation | null;
}
export interface Panel { code: string; name: string; tests: { code: string; name: string; unit: string }[] }

export interface Screening { answers: Record<string, boolean>; status: string; findings: { level: string; message: string }[]; egfr_used: number | null }
export interface QC { verdict: string; issues: { code: string; severity: string; message: string }[]; metrics: Record<string, number>; note?: string }
export interface AiRead { model: string; findings: { name: string; probability: number }[]; flagged: boolean; flag_reasons: string[]; disclaimer: string }
export interface Study {
  id: string; patient_id: string; patient_name: string | null; modality: string; body_part: string; priority: string; indication: string | null; status: string;
  screening: Screening | null; screening_status: string | null; override_reason: string | null; has_image: boolean; image_kind: string | null; qc: QC | null; ai: AiRead | null;
  ai_flagged: boolean; est_dose_msv: number; tech_notes: string | null; patient_summary: string | null; created_at: string; imaged_at: string | null; released_at: string | null;
  prep_instructions: { en: string[]; hi: string[] };
}
export interface PatientStudy { id: string; modality: string; body_part: string; status: string; priority: string; created_at: string; released_at: string | null; prep_instructions: { en: string[]; hi: string[] }; patient_summary: string | null; est_dose_msv: number | null; has_image: boolean }
export interface DosePassport { exams: { id: string; modality: string; body_part: string; date: string; dose_msv: number }[]; by_year: Record<string, number>; total_msv: number; equivalent_days_of_natural_background: number; note: string }

export interface Report {
  id: string; patient_id: string; file_url: string; language: string; uploaded_at: string;
  ai_summary: { summary: string; when_to_seek_care?: string; unmapped?: string[]; note?: string } | null;
  abnormal_values: { items: Array<{ name: string; value: string; normal_range: string; explanation: string }> } | null;
}
export interface DrugInteractionResult {
  interactions: Array<{ drug_a: string; drug_b: string; severity: string; note: string }>; pregnancy_risk_drugs: string[]; kidney_risk_drugs: string[]; liver_risk_drugs: string[];
  plain_language_summary: string; alternative_suggestions: Array<{ replace: string; with: string; reason: string }>; disclaimer: string;
}
export interface AdminUser { id: string; email: string; full_name: string; role: UserRole; is_active: boolean; must_change_password: boolean; locked: boolean; mfa_enabled: boolean; email_verified: boolean; created_at: string | null }
export interface Overview { people: Record<string, unknown>; monitoring: Record<string, unknown>; lab: Record<string, unknown>; imaging: Record<string, unknown> }

// ---------------- auth ----------------
export const login = async (email: string, password: string) => (await api.post<LoginResponse>("/auth/login", { email, password })).data;
export const mfaVerify = async (mfa_token: string, code: string) => (await api.post<TokenResponse>("/auth/mfa/verify", { mfa_token, code })).data;
export const register = async (email: string, password: string, full_name: string, lab?: string | null) => (await api.post<User>("/auth/register", { email, password, full_name, ...(lab ? { lab } : {}) })).data;
export const fetchMe = async () => (await api.get<User>("/auth/me")).data;
export const logoutApi = async () => { const r = tokens.refresh; if (r) await api.post("/auth/logout", { refresh_token: r }).catch(() => undefined); };
export const changePassword = async (current_password: string, new_password: string) => { await api.post("/auth/change-password", { current_password, new_password }); };

// ---------------- patients ----------------
export const listPatients = async (q?: string) => (await api.get<Patient[]>("/patients", { params: q ? { q } : {} })).data;
export const getPatient = async (id: string) => (await api.get<Patient>(`/patients/${id}`)).data;
export const createMyPatientProfile = async (payload: Partial<Patient>) => (await api.post<Patient>("/patients", payload)).data;
export const updatePatient = async (id: string, payload: Partial<Patient>) => (await api.patch<Patient>(`/patients/${id}`, payload)).data;
export const staffRegisterPatient = async (payload: Record<string, unknown>) =>
  (await api.post<{ patient: Patient; temporary_password: string; note: string }>("/patients/register", payload)).data;
export const updateConsent = async (id: string, ai_consent: boolean, consent_method: "self" | "verbal" | "written" = "self") =>
  (await api.patch<Patient>(`/patients/${id}/consent`, { ai_consent, consent_method })).data;

// ---------------- vitals ----------------
export const recordVitals = async (id: string, payload: Record<string, unknown>) => (await api.post<VitalsRecorded>(`/patients/${id}/vitals`, payload)).data;
export const getVitalsTimeline = async (id: string, limit = 50) => (await api.get<Vitals[]>(`/patients/${id}/vitals`, { params: { limit } })).data;
export const getAlerts = async (id: string) => (await api.get<AlertLog[]>(`/patients/${id}/vitals/alerts`)).data;
export const getBoard = async () => (await api.get<BoardRow[]>("/vitals/board")).data;

// ---------------- lab ----------------
export const getLabPanels = async () => (await api.get<{ panels: Panel[] }>("/lab/panels")).data.panels;
export const createLabOrder = async (patient_id: string, panels: string[], priority: "routine" | "urgent", referring_doctor?: string) =>
  (await api.post<LabOrder>("/lab/orders", { patient_id, panels, priority, ...(referring_doctor?.trim() ? { referring_doctor } : {}) })).data;
export const listLabOrders = async (status?: string) => (await api.get<LabOrder[]>("/lab/orders", { params: status ? { status } : {} })).data;
export const getLabOrder = async (id: string) => (await api.get<LabOrder>(`/lab/orders/${id}`)).data;
export const collectLabOrder = async (id: string, body: { confirm_name: string; confirm_dob?: string; skip_reason?: string }) => (await api.post<LabOrder>(`/lab/orders/${id}/collect`, body)).data;
export const scanSample = async (id: string, accession_no: string) => (await api.post<LabOrder>(`/lab/orders/${id}/scan`, { accession_no })).data;
export const amendLabOrder = async (id: string, reason: string) => (await api.post<LabOrder>(`/lab/orders/${id}/amend`, { reason })).data;
export interface Revision { version: number; reason: string; amended_by: string; amended_at: string; snapshot: { results: LabResult[]; explanation: Explanation | null; released_at: string | null; released_by: string | null } }
export const getRevisions = async (id: string) => (await api.get<Revision[]>(`/lab/orders/${id}/revisions`)).data;
/** Authenticated files are fetched as blobs and opened from a temporary URL. */
export const fetchBlobUrl = async (path: string, type: string) => URL.createObjectURL(new Blob([(await api.get(path, { responseType: "arraybuffer" })).data as ArrayBuffer], { type }));
export const openReportPdf = async (id: string) => window.open(await fetchBlobUrl(`/lab/orders/${id}/report.pdf`, "application/pdf"), "_blank");
export const openReportPdfDraft = async (id: string) => window.open(await fetchBlobUrl(`/lab/orders/${id}/report.pdf?draft=true`, "application/pdf"), "_blank");
export const openSampleLabel = async (id: string) => window.open(await fetchBlobUrl(`/lab/orders/${id}/label.svg`, "image/svg+xml"), "_blank");
export const submitLabResults = async (id: string, results: { code: string; value: number; unit?: string }[]) => (await api.put<LabOrder>(`/lab/orders/${id}/results`, { results })).data;
export const extractLabReport = async (id: string, file: File) => {
  const fd = new FormData(); fd.append("file", file);
  return (await api.post<{ order: LabOrder; unmapped: { name: string; value: number; unit: string | null }[]; note: string }>(`/lab/orders/${id}/extract`, fd)).data;
};
export const patchLabResult = async (oid: string, rid: string, body: { value?: number; unit?: string; verified?: boolean }) => (await api.patch<LabOrder>(`/lab/orders/${oid}/results/${rid}`, body)).data;
export const deleteLabResult = async (oid: string, rid: string) => (await api.delete<LabOrder>(`/lab/orders/${oid}/results/${rid}`)).data;
export const draftExplanation = async (id: string, language: "en" | "hi") => (await api.post<LabOrder>(`/lab/orders/${id}/draft-explanation`, { language })).data;
export const releaseLabOrder = async (id: string, body: { summary?: string; items?: { code: string; text: string }[]; when_to_seek_care?: string; language: "en" | "hi"; acknowledge_critical: boolean }) => (await api.post<LabOrder>(`/lab/orders/${id}/release`, body)).data;
export const getPatientLabOrders = async (pid: string) => (await api.get<LabOrder[]>(`/patients/${pid}/lab/orders`)).data;
export const getLabTrend = async (pid: string, code: string) => (await api.get<{ code: string; name: string; unit: string; points: { value: number; at: string; flag: string }[] }>(`/patients/${pid}/lab/trends/${code}`)).data;

// ---------------- imaging ----------------
export const getQuestions = async (m: string) => (await api.get<{ questions: { id: string; text: string }[] }>(`/imaging/questions/${m}`)).data.questions;
export const createStudy = async (payload: { patient_id: string; modality: string; body_part: string; priority: string; indication?: string; referring_doctor?: string }) => (await api.post<Study>("/imaging/studies", payload)).data;
export const listStudies = async (status?: string) => (await api.get<Study[]>("/imaging/studies", { params: status ? { status } : {} })).data;
export const getStudy = async (id: string) => (await api.get<Study>(`/imaging/studies/${id}`)).data;
export const submitScreening = async (id: string, answers: Record<string, boolean>) => (await api.post<Study>(`/imaging/studies/${id}/screening`, { answers })).data;
export const overrideScreening = async (id: string, reason: string) => (await api.post<Study>(`/imaging/studies/${id}/override`, { reason })).data;
export const uploadStudyImage = async (id: string, file: File) => { const fd = new FormData(); fd.append("file", file); return (await api.post<Study>(`/imaging/studies/${id}/image`, fd)).data; };
export const aiSecondLook = async (id: string) => (await api.post<Study>(`/imaging/studies/${id}/ai-second-look`)).data;
export const releaseStudy = async (id: string, tech_notes: string, acknowledge_retake: boolean) => (await api.post<Study>(`/imaging/studies/${id}/release`, { tech_notes, acknowledge_retake })).data;
export const getPatientStudies = async (pid: string) => (await api.get<PatientStudy[]>(`/patients/${pid}/imaging`)).data;
export const getDosePassport = async (pid: string) => (await api.get<DosePassport>(`/patients/${pid}/dose-passport`)).data;
/** Images are behind authentication, so fetch as a blob and turn it into a temporary object URL for <img>. */
export const fetchStudyImageUrl = async (id: string) => URL.createObjectURL((await api.get(`/imaging/studies/${id}/image`, { responseType: "blob" })).data as Blob);

// ---------------- reports / medication / screening ----------------
export const uploadReport = async (pid: string, file: File, language: "en" | "hi") => {
  const fd = new FormData(); fd.append("file", file);
  return (await api.post<Report>(`/patients/${pid}/reports`, fd, { params: { language } })).data;
};
export const listReports = async (pid: string) => (await api.get<Report[]>(`/patients/${pid}/reports`)).data;
export const deleteReport = async (pid: string, rid: string) => { await api.delete(`/patients/${pid}/reports/${rid}`); };
export const checkDrugInteractions = async (medicines: string[]) => (await api.post<DrugInteractionResult>("/clinical/drug-interactions", { medicines })).data;
export const idrs = async (p: { age: number; waist_cm: number; sex: "M" | "F"; activity: string; family_history: string }) =>
  (await api.post<{ score: number; category: string; advice: string; note: string }>("/screening/idrs", p)).data;
export const screeningSummary = async (pid: string) => (await api.get<{ bmi: number | null; bmi_category: string | null; bp: string | null; bp_category: string | null }>(`/patients/${pid}/screening/summary`)).data;

// ---------------- admin ----------------
export const adminListUsers = async (q?: string) => (await api.get<AdminUser[]>("/admin/users", { params: q ? { q } : {} })).data;
export const adminCreateUser = async (email: string, full_name: string, role: string) => (await api.post<{ user: AdminUser; temporary_password: string }>("/admin/users", { email, full_name, role })).data;
export const adminPatchUser = async (id: string, body: { is_active?: boolean; role?: string }) => (await api.patch<AdminUser>(`/admin/users/${id}`, body)).data;
export const adminResetPassword = async (id: string) => (await api.post<{ temporary_password: string }>(`/admin/users/${id}/reset-password`)).data;
export const adminAudit = async (action?: string) => (await api.get<{ at: string; user: string | null; action: string; resource: string; resource_id: string | null }[]>("/admin/audit", { params: { limit: 150, ...(action ? { action } : {}) } })).data;
export const getOverview = async () => (await api.get<Overview>("/analytics/overview")).data;

// ---------------- account: password reset, e-mail, two-step verification, notifications ----------------
export const forgotPassword = async (email: string) => { await api.post("/auth/forgot-password", { email }); };
export const resetPassword = async (token: string, new_password: string) => { await api.post("/auth/reset-password", { token, new_password }); };
export const verifyEmail = async (token: string) => { await api.post("/auth/verify-email", { token }); };
export const resendVerification = async (email: string) => { await api.post("/auth/resend-verification", { email }); };
export const mfaSetup = async (password: string) => (await api.post<{ secret: string; otpauth_uri: string; qr_svg: string }>("/auth/mfa/setup", { password })).data;
export const mfaEnable = async (code: string) => (await api.post<{ recovery_codes: string[]; note: string }>("/auth/mfa/enable", { code })).data;
export const mfaDisable = async (password: string, code: string) => { await api.post("/auth/mfa/disable", { password, code }); };
export const setNotificationPrefs = async (p: { phone: string | null; notify_email: boolean; notify_sms: boolean; notify_whatsapp: boolean }) => (await api.patch<User>("/auth/me/notifications", p)).data;
export const publicVerify = async (orderId: string, code: string) =>
  (await axios.get<{ authentic: boolean; state: "current" | "superseded" | "under_correction"; lab: string; accession_no: string; printed_version: number; latest_version: number; released_at: string | null; patient_initials: string; message: string }>(`${BASE}/public/verify/${orderId}/${code}`)).data;

// ---------------- lab settings, reference ranges, platform ----------------
export interface OrgSettings { tax_pct: string; tax_label: string | null; tax_registration: string | null; invoice_footer: string | null; grievance_officer_name: string | null; grievance_officer_email: string | null; retention_years: number; id: string; slug: string; name: string; address: string | null; phone: string | null; email: string | null; accreditation: string | null; report_footer: string | null; signatory_name: string | null; signatory_title: string | null; accession_prefix: string; has_signature: boolean; registration_link_path: string }
export const getOrg = async () => (await api.get<OrgSettings>("/org")).data;
export const updateOrg = async (p: Partial<OrgSettings>) => (await api.patch<OrgSettings>("/org", p)).data;
export const uploadSignature = async (file: File) => { const fd = new FormData(); fd.append("file", file); return (await api.post<OrgSettings>("/org/signature", fd)).data; };
export const deleteSignature = async () => { await api.delete("/org/signature"); };
export type RangeMap = Record<string, [number | null, number | null]>;
export interface RangeRow { code: string; name: string; unit: string; panel: string; ranges: RangeMap; crit_low: number | null; crit_high: number | null; delta_pct: number; source: "default" | "edited" | "custom"; confirmed: boolean; updated_at: string | null; default_ranges: RangeMap | null }
export const listRanges = async () => (await api.get<{ tests: RangeRow[]; unconfirmed: number; total: number }>("/admin/ranges")).data;
export const editRange = async (code: string, body: { ranges: RangeMap; crit_low: number | null; crit_high: number | null; reason: string }) => (await api.put<RangeRow>(`/admin/ranges/${code}`, body)).data;
export const resetRange = async (code: string, reason: string) => (await api.post<RangeRow>(`/admin/ranges/${code}/reset`, { reason })).data;
export const confirmRange = async (code: string) => (await api.post<RangeRow>(`/admin/ranges/${code}/confirm`)).data;
export const confirmAllRanges = async (reason: string) => (await api.post<{ confirmed: number }>("/admin/ranges/confirm-all", { reason })).data;
export const rangeHistory = async (code: string) => (await api.get<{ at: string; by: string; reason: string; old: Record<string, unknown> | null; new: Record<string, unknown> | null }[]>(`/admin/ranges/${code}/history`)).data;
export const addCustomTest = async (body: { code: string; name: string; unit: string; panel: string; panel_name?: string; aliases: string[]; ranges: RangeMap; crit_low: number | null; crit_high: number | null; reason: string }) => (await api.post<RangeRow>("/admin/tests", body)).data;
export const removeCustomTest = async (code: string) => { await api.delete(`/admin/tests/${code}`); };
export const adminResetMfa = async (id: string) => (await api.post<AdminUser>(`/admin/users/${id}/reset-mfa`)).data;
export const notificationLog = async () => (await api.get<{ at: string; channel: string; template: string; status: string; error: string | null; to: string }[]>("/admin/notifications")).data;
export interface PlatformOrg { id: string; name: string; slug: string; is_active: boolean; users: number; patients: number }
export const platformOrgs = async () => (await api.get<PlatformOrg[]>("/platform/orgs")).data;
export const platformCreateOrg = async (body: { name: string; slug: string; admin_email: string; admin_name: string }) =>
  (await api.post<{ organization: { id: string; name: string; slug: string }; admin_email: string; temporary_password: string; registration_link_path: string }>("/platform/orgs", body)).data;
export const platformSetActive = async (id: string, is_active: boolean) => (await api.patch(`/platform/orgs/${id}`, { is_active })).data;

// ---------------- referring doctor, billing, analysers, privacy ----------------
function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

export interface InvoiceLine { description: string; kind: string; amount: string; unit_price: string; price_missing?: boolean; ref_id: string | null }
export interface PaymentRow { id: string; kind: "payment" | "refund"; amount: string; method: string; reference: string | null; reason: string | null; at: string }
export interface Invoice {
  id: string; invoice_no: string; patient_id: string; patient_name: string | null; status: "unpaid" | "partial" | "paid" | "void"; lines: InvoiceLine[];
  subtotal: string; discount: string; discount_reason: string | null; tax_pct: string; tax_label: string | null; tax_amount: string; total: string; paid: string; balance: string;
  notes: string | null; issued_at: string; void_reason: string | null; payments?: PaymentRow[];
}
export interface Unbilled { lab_orders: { id: string; total: string; lines: InvoiceLine[] }[]; studies: { id: string; line: InvoiceLine }[] }
export interface BillingSummary { days: number; invoiced: string; invoices: number; collected: string; outstanding: string; by_method: Record<string, string> }
export const unbilledFor = async (patientId: string) => (await api.get<Unbilled>(`/billing/unbilled/${patientId}`)).data;
export const createInvoice = async (body: { patient_id: string; lab_order_ids: string[]; study_ids: string[]; extra_lines: { description: string; amount: string }[]; discount: string; discount_reason?: string; confirm_unpriced: boolean }) =>
  (await api.post<Invoice>("/billing/invoices", body)).data;
export const listInvoices = async (state?: string) => (await api.get<Invoice[]>("/billing/invoices", { params: state ? { state } : {} })).data;
export const getInvoice = async (id: string) => (await api.get<Invoice>(`/billing/invoices/${id}`)).data;
export const payInvoice = async (id: string, body: { amount: string; method: string; reference?: string; idempotency_key: string }) => (await api.post<Invoice>(`/billing/invoices/${id}/payments`, body)).data;
export const refundInvoice = async (id: string, body: { amount: string; method: string; reason: string }) => (await api.post<Invoice>(`/billing/invoices/${id}/refunds`, body)).data;
export const voidInvoice = async (id: string, reason: string) => (await api.post<Invoice>(`/billing/invoices/${id}/void`, { reason })).data;
export const billingSummary = async (days = 30) => (await api.get<BillingSummary>("/billing/summary", { params: { days } })).data;
export const patientInvoices = async (patientId: string) => (await api.get<Invoice[]>(`/patients/${patientId}/invoices`)).data;
export const openInvoicePdf = async (id: string) => window.open(await fetchBlobUrl(`/billing/invoices/${id}/invoice.pdf`, "application/pdf"), "_blank");
export const openReceiptPdf = async (paymentId: string) => window.open(await fetchBlobUrl(`/billing/payments/${paymentId}/receipt.pdf`, "application/pdf"), "_blank");

export interface PriceList { panels: { code: string; name: string; price: string | null; tests: { code: string; name: string; price: string | null }[] }[]; imaging: { code: string; label: string; price: string | null }[] }
export const getPrices = async () => (await api.get<PriceList>("/admin/prices")).data;
export const setPrices = async (items: { kind: "test" | "panel" | "imaging"; code: string; price: string | null }[]) => (await api.put<{ updated: number }>("/admin/prices", { items })).data;

export interface Instrument { id: string; name: string; vendor_model: string | null; protocol: "hl7" | "astm"; active: boolean; key_prefix: string; last_seen_at: string | null; codes: number }
export interface InboxMessage { id: string; instrument: string; status: string; accession_no: string | null; order_id: string | null; error: string | null; applied: string[]; unmapped: { code: string; name: string; value: number; unit: string | null }[]; skipped: { code: string; reason: string }[]; received_at: string }
export const listInstruments = async () => (await api.get<Instrument[]>("/admin/instruments")).data;
export const createInstrument = async (body: { name: string; vendor_model?: string; protocol: "hl7" | "astm" }) => (await api.post<{ instrument: Instrument; api_key: string; note: string }>("/admin/instruments", body)).data;
export const patchInstrument = async (id: string, body: { name?: string; active?: boolean }) => (await api.patch<Instrument>(`/admin/instruments/${id}`, body)).data;
export const rotateInstrumentKey = async (id: string) => (await api.post<{ instrument: Instrument; api_key: string; note: string }>(`/admin/instruments/${id}/rotate-key`)).data;
export const getInstrumentCodes = async (id: string) => (await api.get<{ instrument_code: string; analyte_code: string; unit: string | null }[]>(`/admin/instruments/${id}/codes`)).data;
export const putInstrumentCodes = async (id: string, rows: { instrument_code: string; analyte_code: string; unit?: string | null }[]) => (await api.put<{ saved: number }>(`/admin/instruments/${id}/codes`, rows)).data;
export const analyserInbox = async (state?: string) => (await api.get<InboxMessage[]>("/lab/analyser-inbox", { params: state ? { state } : {} })).data;
export const attachAnalyserMessage = async (id: string, order_id: string, confirm_mismatch = false) => (await api.post<InboxMessage>(`/lab/analyser-inbox/${id}/attach`, { order_id, confirm_mismatch })).data;
export const dismissAnalyserMessage = async (id: string, reason: string) => (await api.post<InboxMessage>(`/lab/analyser-inbox/${id}/dismiss`, { reason })).data;

export interface PrivacyNotice { laboratory: string; grievance_officer: { name: string | null; email: string | null }; retention_years: number; rights: string[] }
export interface ErasureRequest { id: string; status: "pending" | "partial" | "erased" | "rejected"; reason: string | null; decision_note: string | null; created_at: string; decided_at: string | null;
  patient_id?: string; patient_name?: string; retention?: { clinical_records: { lab_reports: number; scans: number; vitals: number }; in_progress: number; retention_years: number; earliest_full_erasure: string | null; can_erase: boolean; blocking_reasons: string[] } }
export const privacyNotice = async (lab?: string | null) => (await axios.get<PrivacyNotice>(`${BASE}/public/privacy-notice`, { params: lab ? { lab } : {} })).data;
export const exportMyData = async (password: string, code?: string) => {
  const r = await api.post("/privacy/export", { password, ...(code ? { code } : {}) }, { responseType: "blob" });
  saveBlob(r.data as Blob, "my-health-data.zip");
};
export const adminExportPatient = async (patientId: string, password: string, code?: string) => {
  const r = await api.post(`/admin/patients/${patientId}/export`, { password, ...(code ? { code } : {}) }, { responseType: "blob" });
  saveBlob(r.data as Blob, "patient-data.zip");
};
export const requestErasure = async (password: string, reason?: string, code?: string) => (await api.post<ErasureRequest & { what_happens_next: string }>("/privacy/erasure-requests", { password, reason, ...(code ? { code } : {}) })).data;
export const myErasureRequests = async () => (await api.get<ErasureRequest[]>("/privacy/erasure-requests/mine")).data;
export const adminErasureRequests = async (state?: string) => (await api.get<ErasureRequest[]>("/admin/privacy/requests", { params: state ? { state } : {} })).data;
export const decideErasure = async (id: string, action: "reject" | "close_account" | "erase", note: string) => (await api.post<ErasureRequest>(`/admin/privacy/requests/${id}/decide`, { action, note })).data;
export const adminRequestErasure = async (patientId: string, note: string) => (await api.post<ErasureRequest>(`/admin/patients/${patientId}/erasure-requests`, { note })).data;
