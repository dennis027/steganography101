import { HttpClient, HttpParams, HttpResponse } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, tap } from 'rxjs';
import { API, csrfStore } from './api-base';
import {
  AlgorithmInfo, AuditEntry, CaseDetail, CaseMember, CaseReport, CaseRole, CaseStatus, CaseSummary, ChainVerification, CompareResponse,
  CustodyEvent, EmbedResponse, EvidenceDetail, EvidenceItem, EvidenceOperation, ExtractResponse, Finding, ModelCard, Operation, Page, User, AdminUser, DashboardData, Role, SystemInfo,
  TextEmbedResult, TextExtractResult, AppNotification, SearchHit,
  UserSessionInfo, TwoFactorStatus, TwoFactorSetup, ApiTokenInfo, BatchScan, EmbedPreset,
  HashSet, HashImportResult, HashEntryRow, EvidenceHashMatch, HashMatch,
  CaseTask, CaseComment, PersonRef, TimelineEvent, SignInActivity, HealthReport } from './models';


@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);

  csrf(): Observable<{ csrfToken: string }> {
    return this.http.get<{ csrfToken: string }>(`${API}/auth/csrf`).pipe(tap((r) => (csrfStore.token = r.csrfToken)));
  }
  login(username: string, password: string): Observable<User | { mfa_required: true }> {
    return this.http.post<User | { mfa_required: true }>(`${API}/auth/login`, { username, password });
  }
  loginVerify(code: string): Observable<User> {
    return this.http.post<User>(`${API}/auth/login/verify`, { code });
  }
  logout(): Observable<void> {
    return this.http.post<void>(`${API}/auth/logout`, {});
  }
  me(): Observable<User> {
    return this.http.get<User>(`${API}/auth/me`);
  }

  algorithms(): Observable<{ algorithms: AlgorithmInfo[] }> {
    return this.http.get<{ algorithms: AlgorithmInfo[] }>(`${API}/algorithms`);
  }

  capacity(form: FormData, media: 'image' | 'audio' | 'video' = 'image'): Observable<any> {
    return this.http.post(`${API}/stego/${media}/capacity`, form);
  }
  compare(form: FormData): Observable<CompareResponse> {
    return this.http.post<CompareResponse>(`${API}/stego/image/compare`, form);
  }

  embed(form: FormData, media: 'image' | 'audio' | 'video' = 'image'): Observable<EmbedResponse> {
    return this.http.post<EmbedResponse>(`${API}/stego/${media}/embed`, form);
  }
  extract(form: FormData, media: 'image' | 'audio' | 'video' = 'image'): Observable<ExtractResponse> {
    return this.http.post<ExtractResponse>(`${API}/stego/${media}/extract`, form);
  }

  /** Queue steganalysis; returns the QUEUED operation (202). Poll operation(id) for the result. */
  analyze(form: FormData, media: 'image' | 'audio'): Observable<Operation> {
    return this.http.post<Operation>(`${API}/analysis/${media}`, form);
  }

  robustnessOptions(): Observable<{ attacks: { id: string; label: string }[]; ecc_levels: { id: string; parity_bytes: number }[] }> {
    return this.http.get<{ attacks: { id: string; label: string }[]; ecc_levels: { id: string; parity_bytes: number }[] }>(
      `${API}/stego/robustness/options`);
  }
  /** Queue a robustness matrix; returns the QUEUED operation (202). */
  robustness(form: FormData): Observable<Operation> {
    return this.http.post<Operation>(`${API}/stego/image/robustness`, form);
  }

  mlModels(): Observable<{ default: string; models: ModelCard[] }> {
    return this.http.get<{ default: string; models: ModelCard[] }>(`${API}/ml/models`);
  }
  /** Queue ML classification; returns the QUEUED operation (202). */
  classify(form: FormData): Observable<Operation> {
    return this.http.post<Operation>(`${API}/ml/classify`, form);
  }

  operations(params: Record<string, string> = {}, cursorUrl?: string): Observable<Page<Operation>> {
    if (cursorUrl) return this.http.get<Page<Operation>>(this.relative(cursorUrl));
    return this.http.get<Page<Operation>>(`${API}/operations`, { params: new HttpParams({ fromObject: params }) });
  }
  operation(id: string): Observable<Operation> {
    return this.http.get<Operation>(`${API}/operations/${id}`);
  }

  fileBlob(id: string): Observable<Blob> {
    return this.http.get(`${API}/files/${id}/download`, { responseType: 'blob' });
  }
  downloadUrl(id: string): string {
    return `${API}/files/${id}/download`;
  }

  /** CSV exports (`/operations/export.csv`, `/audit/export.csv`, `/cases/{id}/evidence.csv`). */
  health(): Observable<HealthReport> {
    return this.http.get<HealthReport>(`${API}/admin/health`);
  }
  signIns(): Observable<SignInActivity> {
    return this.http.get<SignInActivity>(`${API}/auth/signins`);
  }
  forgetDevice(id: number): Observable<void> {
    return this.http.delete<void>(`${API}/auth/devices/${id}`);
  }
  caseTasks(caseId: string): Observable<{ results: CaseTask[] }> {
    return this.http.get<{ results: CaseTask[] }>(`${API}/cases/${caseId}/tasks`);
  }
  createTask(caseId: string, body: Record<string, unknown>): Observable<CaseTask> {
    return this.http.post<CaseTask>(`${API}/cases/${caseId}/tasks`, body);
  }
  updateTask(id: string, body: Record<string, unknown>): Observable<CaseTask> {
    return this.http.patch<CaseTask>(`${API}/tasks/${id}`, body);
  }
  deleteTask(id: string): Observable<void> {
    return this.http.delete<void>(`${API}/tasks/${id}`);
  }
  myTasks(): Observable<{ results: CaseTask[] }> {
    return this.http.get<{ results: CaseTask[] }>(`${API}/tasks/mine`);
  }
  caseComments(caseId: string): Observable<{ results: CaseComment[]; members: PersonRef[]; can_post: boolean }> {
    return this.http.get<{ results: CaseComment[]; members: PersonRef[]; can_post: boolean }>(`${API}/cases/${caseId}/comments`);
  }
  postComment(caseId: string, body: string): Observable<CaseComment> {
    return this.http.post<CaseComment>(`${API}/cases/${caseId}/comments`, { body });
  }
  caseTimeline(caseId: string, kinds: string[] = []): Observable<{ results: TimelineEvent[]; kinds: string[] }> {
    return this.http.get<{ results: TimelineEvent[]; kinds: string[] }>(`${API}/cases/${caseId}/timeline`,
      { params: kinds.length ? { kinds: kinds.join(',') } : {} });
  }
  caseBundleUrl(caseId: string, originals: boolean): string {
    return `${API}/cases/${caseId}/bundle.zip${originals ? '?originals=1' : ''}`;
  }
  hashsets(): Observable<{ results: HashSet[] }> {
    return this.http.get<{ results: HashSet[] }>(`${API}/hashsets`);
  }
  hashset(id: string): Observable<HashSet> {
    return this.http.get<HashSet>(`${API}/hashsets/${id}`);
  }
  createHashset(body: { name: string; category: string; description: string }): Observable<HashSet> {
    return this.http.post<HashSet>(`${API}/hashsets`, body);
  }
  updateHashset(id: string, body: Partial<Pick<HashSet, 'name' | 'description' | 'category' | 'active'>>): Observable<HashSet> {
    return this.http.patch<HashSet>(`${API}/hashsets/${id}`, body);
  }
  deleteHashset(id: string): Observable<void> {
    return this.http.delete<void>(`${API}/hashsets/${id}`);
  }
  hashEntries(id: string, q = '', offset = 0): Observable<{ count: number; offset: number; results: HashEntryRow[] }> {
    return this.http.get<{ count: number; offset: number; results: HashEntryRow[] }>(`${API}/hashsets/${id}/entries`,
      { params: { q, offset } });
  }
  importHashes(id: string, body: FormData | { text: string }): Observable<HashImportResult> {
    return this.http.post<HashImportResult>(`${API}/hashsets/${id}/entries`, body);
  }
  deleteHashEntry(id: string, sha256: string): Observable<void> {
    return this.http.delete<void>(`${API}/hashsets/${id}/entries/${sha256}`);
  }
  hashMatches(): Observable<{ results: EvidenceHashMatch[] }> {
    return this.http.get<{ results: EvidenceHashMatch[] }>(`${API}/hashsets/matches`);
  }
  hashLookup(sha256: string[]): Observable<{ matches: Record<string, HashMatch[]> }> {
    return this.http.post<{ matches: Record<string, HashMatch[]> }>(`${API}/hashsets/lookup`, { sha256 });
  }
  exportCsv(path: string, params: Record<string, string> = {}): Observable<HttpResponse<Blob>> {
    return this.http.get(`${API}${path}`, { params: new HttpParams({ fromObject: params }), responseType: 'blob',
      observe: 'response' });
  }
  search(q: string): Observable<{ query: string; results: SearchHit[] }> {
    return this.http.get<{ query: string; results: SearchHit[] }>(`${API}/search`, { params: { q } });
  }

  // ---- Batch steganalysis ----
  createBatch(name: string): Observable<BatchScan> {
    return this.http.post<BatchScan>(`${API}/analysis/batch`, { name });
  }
  batch(id: string): Observable<BatchScan> {
    return this.http.get<BatchScan>(`${API}/analysis/batch/${id}`);
  }
  addBatchFile(id: string, file: File): Observable<{ id: string; status: string }> {
    const fd = new FormData();
    fd.append('file', file);
    return this.http.post<{ id: string; status: string }>(`${API}/analysis/batch/${id}/files`, fd);
  }
  startBatch(id: string): Observable<BatchScan> {
    return this.http.post<BatchScan>(`${API}/analysis/batch/${id}/start`, {});
  }

  presets(media: string): Observable<{ results: EmbedPreset[] }> {
    return this.http.get<{ results: EmbedPreset[] }>(`${API}/presets`, { params: { media } });
  }
  savePreset(body: Omit<EmbedPreset, 'id' | 'created_at'>): Observable<EmbedPreset> {
    return this.http.post<EmbedPreset>(`${API}/presets`, body);
  }
  deletePreset(id: string): Observable<void> {
    return this.http.delete<void>(`${API}/presets/${id}`);
  }

  // ---- My account ----
  updateProfile(body: { full_name?: string; email?: string }): Observable<User> {
    return this.http.patch<User>(`${API}/auth/me`, body);
  }
  changePassword(current_password: string, new_password: string): Observable<void> {
    return this.http.post<void>(`${API}/auth/password`, { current_password, new_password });
  }
  sessions(): Observable<{ results: UserSessionInfo[] }> {
    return this.http.get<{ results: UserSessionInfo[] }>(`${API}/auth/sessions`);
  }
  revokeSession(id: number): Observable<void> {
    return this.http.delete<void>(`${API}/auth/sessions/${id}`);
  }
  revokeOtherSessions(): Observable<{ revoked: number }> {
    return this.http.post<{ revoked: number }>(`${API}/auth/sessions/revoke-others`, {});
  }
  twoFactor(): Observable<TwoFactorStatus> {
    return this.http.get<TwoFactorStatus>(`${API}/auth/2fa`);
  }
  twoFactorSetup(): Observable<TwoFactorSetup> {
    return this.http.post<TwoFactorSetup>(`${API}/auth/2fa/setup`, {});
  }
  twoFactorConfirm(code: string): Observable<TwoFactorStatus> {
    return this.http.post<TwoFactorStatus>(`${API}/auth/2fa/confirm`, { code });
  }
  twoFactorDisable(password: string, code: string): Observable<TwoFactorStatus> {
    return this.http.post<TwoFactorStatus>(`${API}/auth/2fa/disable`, { password, code });
  }
  recoveryCodes(code: string): Observable<TwoFactorStatus> {
    return this.http.post<TwoFactorStatus>(`${API}/auth/2fa/recovery-codes`, { code });
  }
  tokens(): Observable<{ results: ApiTokenInfo[]; expiry_days: number[] }> {
    return this.http.get<{ results: ApiTokenInfo[]; expiry_days: number[] }>(`${API}/auth/tokens`);
  }
  createToken(name: string, expires_in_days: number): Observable<ApiTokenInfo> {
    return this.http.post<ApiTokenInfo>(`${API}/auth/tokens`, { name, expires_in_days });
  }
  revokeToken(id: string): Observable<ApiTokenInfo> {
    return this.http.delete<ApiTokenInfo>(`${API}/auth/tokens/${id}`);
  }
  resetTwoFactor(userId: string): Observable<AdminUser> {
    return this.http.post<AdminUser>(`${API}/admin/users/${userId}/reset-2fa`, {});
  }

  // ---- Notifications ----
  notifications(): Observable<{ unread: number; results: AppNotification[] }> {
    return this.http.get<{ unread: number; results: AppNotification[] }>(`${API}/notifications`);
  }
  markNotificationRead(id: string): Observable<AppNotification> {
    return this.http.post<AppNotification>(`${API}/notifications/${id}/read`, {});
  }
  markAllNotificationsRead(): Observable<{ marked: number }> {
    return this.http.post<{ marked: number }>(`${API}/notifications/read-all`, {});
  }

  // ---- Forensic toolkit & text steganography ----
  tool<T>(name: 'metadata' | 'ela' | 'bitplane' | 'hidden' | 'diff' | 'profile' | 'jpeg' | 'spectrogram', form: FormData): Observable<T> {
    return this.http.post<T>(`${API}/tools/${name}`, form);
  }
  toolBlob(name: 'scrub' | 'carve', form: FormData): Observable<HttpResponse<Blob>> {
    return this.http.post(`${API}/tools/${name}`, form, { responseType: 'blob', observe: 'response' });
  }
  textEmbed(body: { cover: string; message: string; password?: string }): Observable<TextEmbedResult> {
    return this.http.post<TextEmbedResult>(`${API}/stego/text/embed`, body);
  }
  textExtract(body: { text: string; password?: string }): Observable<TextExtractResult> {
    return this.http.post<TextExtractResult>(`${API}/stego/text/extract`, body);
  }

  audit(params: Record<string, string> = {}, cursorUrl?: string): Observable<Page<AuditEntry>> {
    if (cursorUrl) return this.http.get<Page<AuditEntry>>(this.relative(cursorUrl));
    return this.http.get<Page<AuditEntry>>(`${API}/audit`, { params: new HttpParams({ fromObject: params }) });
  }
  verifyAudit(): Observable<ChainVerification> {
    return this.http.get<ChainVerification>(`${API}/audit/verify`);
  }

  // ---- Dashboard & administration (Phase 11) ----
  dashboard(): Observable<DashboardData> {
    return this.http.get<DashboardData>(`${API}/dashboard`);
  }
  adminUsers(): Observable<{ results: AdminUser[]; roles: { id: Role; label: string }[] }> {
    return this.http.get<{ results: AdminUser[]; roles: { id: Role; label: string }[] }>(`${API}/admin/users`);
  }
  createUser(body: { username: string; full_name: string; email: string; roles: Role[]; password: string }): Observable<AdminUser> {
    return this.http.post<AdminUser>(`${API}/admin/users`, body);
  }
  updateUser(id: string, body: Partial<Pick<AdminUser, 'full_name' | 'email' | 'roles' | 'is_active'>>): Observable<AdminUser> {
    return this.http.patch<AdminUser>(`${API}/admin/users/${id}`, body);
  }
  resetPassword(id: string, password: string): Observable<void> {
    return this.http.post<void>(`${API}/admin/users/${id}/password`, { password });
  }
  systemInfo(): Observable<SystemInfo> {
    return this.http.get<SystemInfo>(`${API}/admin/system`);
  }

  // ---- Cases & evidence (Phase 10) ----
  cases(): Observable<{ results: CaseSummary[] }> {
    return this.http.get<{ results: CaseSummary[] }>(`${API}/cases`);
  }
  createCase(body: { title: string; description: string }): Observable<CaseSummary> {
    return this.http.post<CaseSummary>(`${API}/cases`, body);
  }
  case(id: string): Observable<CaseDetail> {
    return this.http.get<CaseDetail>(`${API}/cases/${id}`);
  }
  setCaseStatus(id: string, status: CaseStatus): Observable<CaseSummary> {
    return this.http.patch<CaseSummary>(`${API}/cases/${id}`, { status });
  }
  members(id: string): Observable<{ members: CaseMember[]; candidates: { username: string; display_name: string }[] }> {
    return this.http.get<{ members: CaseMember[]; candidates: { username: string; display_name: string }[] }>(`${API}/cases/${id}/members`);
  }
  addMember(id: string, username: string, role_in_case: CaseRole): Observable<CaseMember> {
    return this.http.post<CaseMember>(`${API}/cases/${id}/members`, { username, role_in_case });
  }
  removeMember(id: string, username: string): Observable<void> {
    return this.http.delete<void>(`${API}/cases/${id}/members/${encodeURIComponent(username)}`);
  }
  evidenceList(caseId: string): Observable<{ results: EvidenceItem[] }> {
    return this.http.get<{ results: EvidenceItem[] }>(`${API}/cases/${caseId}/evidence`);
  }
  registerEvidence(caseId: string, form: FormData): Observable<EvidenceItem> {
    return this.http.post<EvidenceItem>(`${API}/cases/${caseId}/evidence`, form);
  }
  evidence(id: string): Observable<EvidenceDetail> {
    return this.http.get<EvidenceDetail>(`${API}/evidence/${id}`);
  }
  verifyEvidence(id: string): Observable<EvidenceItem> {
    return this.http.post<EvidenceItem>(`${API}/evidence/${id}/verify`, {});
  }
  custody(id: string): Observable<{ results: CustodyEvent[] }> {
    return this.http.get<{ results: CustodyEvent[] }>(`${API}/evidence/${id}/custody`);
  }
  analyzeEvidence(id: string, method: 'statistical' | 'ml'): Observable<Operation> {
    return this.http.post<Operation>(`${API}/evidence/${id}/analyze`, { method });
  }
  evidenceDownloadUrl(id: string): string {
    return `${API}/evidence/${id}/download`;
  }
  caseOperations(caseId: string): Observable<{ results: EvidenceOperation[] }> {
    return this.http.get<{ results: EvidenceOperation[] }>(`${API}/cases/${caseId}/operations`);
  }
  findings(caseId: string): Observable<{ results: Finding[] }> {
    return this.http.get<{ results: Finding[] }>(`${API}/cases/${caseId}/findings`);
  }
  addFinding(caseId: string, body: Record<string, unknown>): Observable<Finding> {
    return this.http.post<Finding>(`${API}/cases/${caseId}/findings`, body);
  }
  reports(caseId: string): Observable<{ results: CaseReport[] }> {
    return this.http.get<{ results: CaseReport[] }>(`${API}/cases/${caseId}/reports`);
  }
  generateReport(caseId: string, body: { evidence_ids: string[]; analyst_conclusion: string }): Observable<CaseReport> {
    return this.http.post<CaseReport>(`${API}/cases/${caseId}/reports`, body);
  }
  reportDownloadUrl(id: string, format: 'pdf' | 'json'): string {
    return `${API}/reports/${id}/download?format=${format}`;
  }

  /** Cursor links come back absolute; keep requests same-origin. */
  relative(url: string): string {
    try {
      const u = new URL(url, window.location.origin);
      return u.pathname + u.search;
    } catch {
      return url;
    }
  }
}
